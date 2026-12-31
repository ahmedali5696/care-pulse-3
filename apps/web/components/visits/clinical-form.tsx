"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import {
  CLINICAL_FIELDS, authoredClinicalValue, clinicalEditPatch, conflictActionAllowed,
  guardAllowsDispatch, guardMatchesVisit, readClinicalReceipt, reconcileClinicalEdits,
  visitRevisionKey,
  type ClinicalDraft, type ClinicalEdits,
  type ClinicalField, type MutationReceipt, type VisitDetail, type VisitSnapshotGuard,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

export type ClinicalFormHandle = {
  dirty: boolean;
  save: (onSettled: (saved: boolean, unknown?: boolean) => void) => void;
  discard: () => void;
  focusEditor: () => void;
};

function displayedDraft(
  visit: VisitDetail, edits: ClinicalEdits, conflicts: ClinicalField[],
): ClinicalDraft {
  const draft = {} as ClinicalDraft;
  for (const field of CLINICAL_FIELDS) {
    const edit = conflicts.includes(field) ? undefined : edits[field];
    draft[field] = edit ? (edit.intent ?? "") : (authoredClinicalValue(visit, field) ?? "");
  }
  return draft;
}

/**
 * Doctor-only explicit-save documentation. Each edited field keeps its
 * baseline, local intent and fresh verified server value so a refresh never
 * mixes stale intent with a new revision. Only resolved changed fields are
 * submitted; post-terminal corrections keep the terminal state.
 */
export function ClinicalForm({ visit, stale, onSaved, registerHandle, guard, onDefinitiveDenial }: {
  visit: VisitDetail;
  stale: boolean;
  onSaved: () => void;
  registerHandle: (handle: ClinicalFormHandle | null) => void;
  guard: VisitSnapshotGuard;
  onDefinitiveDenial: () => void;
}) {
  const t = useTranslations("visit");
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<MutationReceipt>(visit, guard, onDefinitiveDenial);
  const [edits, setEdits] = useState<ClinicalEdits>({});
  const [conflicts, setConflicts] = useState<ClinicalField[]>([]);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const firstField = useRef<HTMLTextAreaElement>(null);
  const settled = useRef<((saved: boolean, unknown?: boolean) => void) | null>(null);
  const conflictKeys = useRef<Partial<Record<ClinicalField, string>>>({});
  const unknownNotified = useRef(false);
  const formId = useId();
  const terminal = visit.status !== "In Examination";
  const draft = displayedDraft(visit, edits, conflicts);
  // Dirty tracks what a save would actually send (plus unresolved conflicts);
  // a field edited back to its authored value is not unsaved work.
  const dirty = Object.keys(clinicalEditPatch(edits, conflicts)).length > 0 || conflicts.length > 0;
  // Stale (unrevalidated) facts keep the draft mounted but block saving.
  const locked = recovery.locked || command.pending || stale || conflicts.length > 0;
  // Conflict choices stay available under an unresolved conflict but not
  // while a refresh is revalidating or the guard is invalidated.
  const conflictLocked = recovery.locked || command.pending || stale ||
    !guardAllowsDispatch(guard, guard.generation);

  useEffect(() => {
    if (Object.keys(edits).length === 0) return;
    // Reconcile against each freshly verified Visit; the server value decides
    // whether an authored edit survives, is already applied, or needs a choice.
    const next = reconcileClinicalEdits(visit, edits);
    setEdits(next.edits);
    setConflicts(next.conflicts);
    conflictKeys.current = Object.fromEntries(
      next.conflicts.map(field => [field, visitRevisionKey(visit)]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visit]);

  useEffect(() => {
    // Uncertain outcome stays in save recovery: notify the gate so it can
    // unblock Return to editing, but keep the callback for reconciliation.
    if (command.unknown && settled.current && !unknownNotified.current) {
      unknownNotified.current = true;
      settled.current(false, true);
    }
  }, [command.unknown]);

  function changeField(field: ClinicalField, value: string) {
    if (recovery.isLocked() || !guardMatchesVisit(guard, visit) ||
        !guardAllowsDispatch(guard, guard.generation)) return;
    const intent = value === "" ? null : value;
    const baseline = authoredClinicalValue(visit, field);
    setEdits(previous => {
      const next = { ...previous };
      // Typing back to the displayed server value accepts it: no edit remains.
      if (intent === baseline) delete next[field];
      else next[field] = { baseline, intent };
      return next;
    });
    setConflicts(previous => previous.filter(item => item !== field));
  }

  function resolveConflict(field: ClinicalField, keepEdit: boolean) {
    // Synchronous snapshot fence: a refresh that has begun (revalidating),
    // an invalidated guard, or a newer published snapshot blocks this
    // obsolete choice before it can clear a fresh conflict or discarded
    // intent.
    if (!conflicts.includes(field)) return;
    const recorded = conflictKeys.current[field];
    if (recorded === undefined || !conflictActionAllowed(guard, visit, recorded)) return;
    setConflicts(previous => previous.filter(item => item !== field));
    if (keepEdit) {
      setEdits(previous => previous[field] ? {
        ...previous,
        [field]: { ...previous[field]!, baseline: authoredClinicalValue(visit, field) },
      } : previous);
    } else {
      setEdits(previous => {
        const next = { ...previous };
        delete next[field];
        return next;
      });
    }
  }

  function save(onSettled?: (saved: boolean, unknown?: boolean) => void) {
    // Blocking state wins over the empty-patch no-op: an unresolved conflict,
    // stale lock, active revalidation or invalidated guard must never be
    // reported as a successful save.
    if (recovery.isLocked() || command.pending || stale || conflicts.length > 0 ||
        !guardMatchesVisit(guard, visit) ||
        !guardAllowsDispatch(guard, guard.generation)) {
      onSettled?.(false);
      return;
    }
    const patch = clinicalEditPatch(edits, conflicts);
    if (Object.keys(patch).length === 0) { onSettled?.(true); return; }
    settled.current = onSettled ?? null;
    unknownNotified.current = false;
    setNotice(null);
    // Callbacks must not mutate edits/notices for a snapshot superseded
    // during the await; settlement callbacks still fire so a gate holding
    // its continuation is never left hanging.
    const capturedGeneration = guard.generation;
    command.send("PATCH", `/api/visits/${visit.visit_id}`, {
      ...patch, expected_visit_revision: visit.visit_revision,
    }, {
      validate: data => readClinicalReceipt(data, visit),
      verifyCurrent: (current, receipt) =>
        current.status === receipt.status &&
        current.visit_revision >= receipt.visit_revision &&
        CLINICAL_FIELDS.every(field =>
          !(field in patch) || (current.clinical?.[field] ?? null) === patch[field]),
      onConfirmed: () => {
        const callback = settled.current; settled.current = null;
        if (guard.generation === capturedGeneration) {
          setEdits(previous => {
            const next = { ...previous };
            for (const field of Object.keys(patch) as ClinicalField[]) delete next[field];
            return next;
          });
          setNotice({ role: "status", key: "clinicalSaved" });
        }
        // A gate continuation owns its single composed revalidation; only a
        // standalone save triggers the general refresh.
        if (callback) callback(true);
        else onSaved();
      },
      onConflict: () => {
        if (guard.generation === capturedGeneration) {
          setNotice({ role: "alert", key: "conflict" });
        }
      },
      onDefinitiveError: error => {
        if (guard.generation === capturedGeneration) {
          setNotice({ role: "alert",
            key: error instanceof ApiError && error.status === 409 ? "conflict" : "actionFailed" });
        }
        const callback = settled.current; settled.current = null;
        callback?.(false);
      },
    });
  }

  useEffect(() => {
    registerHandle({
      dirty,
      save: onSettled => save(onSettled),
      discard: () => { setEdits({}); setConflicts([]); setNotice(null); },
      focusEditor: () => firstField.current?.focus(),
    });
    return () => registerHandle(null);
    // The handle must always close over the current edits and visit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, edits, conflicts, visit, command.pending, stale]);

  return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
    <h2 id={`${formId}-title`} tabIndex={-1}>{t(terminal ? "correctTitle" : "clinicalTitle")}</h2>
    <p className={styles.muted}>{t(terminal ? "correctIntro" : "clinicalIntro")}</p>
    <p role="status" className={notice?.role === "status" ? styles.status : styles.quietStatus}>
      {notice?.role === "status" ? t(notice.key) : null}
    </p>
    <p role="alert" className={notice?.role === "alert" ? styles.error : styles.quietStatus}>
      {notice?.role === "alert" ? t(notice.key) : null}
    </p>
    {dirty && <p role="status" className={styles.muted}>{t("unsavedChanges")}</p>}
    {conflicts.length > 0 && <div role="alert" className={styles.error}>
      <h3>{t("conflictTitle")}</h3>
      <p>{t("conflictHint")}</p>
      {conflicts.map(field => <div key={field} className={styles.actions}>
        <span>{t(`fields.${field}`)}</span>
        <button type="button" className="button-secondary"
          disabled={conflictLocked}
          onClick={() => resolveConflict(field, false)}>{t("useCurrentValue")}</button>
        <button type="button" className="button-secondary"
          disabled={conflictLocked}
          onClick={() => resolveConflict(field, true)}>{t("keepMyEdit")}</button>
      </div>)}
    </div>}
    <form aria-busy={command.pending} onSubmit={event => { event.preventDefault(); save(); }}>
      <div className={styles.fields}>
        {CLINICAL_FIELDS.map((field, index) => <div className={styles.field} key={field}>
          <label htmlFor={`${formId}-${field}`}>{t(`fields.${field}`)}</label>
          <textarea id={`${formId}-${field}`} ref={index === 0 ? firstField : undefined}
            dir="auto" value={draft[field]} disabled={locked}
            onChange={event => changeField(field, event.target.value)} />
        </div>)}
      </div>
      <div className={styles.actions}>
        <button type="submit" className="button-primary"
          disabled={locked || !dirty} aria-disabled={locked || !dirty}>
          {t(command.pending ? "saving" : terminal ? "saveCorrection" : "saveClinical")}
        </button>
      </div>
    </form>
    {command.unknown && <div>
      <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
      <button type="button" className="button-secondary" disabled={command.pending}
        onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
    </div>}
  </section>;
}
