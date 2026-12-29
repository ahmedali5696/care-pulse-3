"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import {
  CLINICAL_FIELDS, changedClinicalFields, draftFromVisit, hasUnsavedClinical,
  readClinicalReceipt, type ClinicalDraft, type MutationReceipt, type VisitDetail,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

export type ClinicalFormHandle = {
  dirty: boolean;
  save: (onSettled: (saved: boolean, unknown?: boolean) => void) => void;
  discard: () => void;
  focusEditor: () => void;
};

/**
 * Doctor-only explicit-save documentation. Only changed permitted fields are
 * submitted with the current Visit revision; post-terminal corrections keep
 * the terminal state. The parent owns the unsaved-edit gate before either
 * terminal action through the registered handle.
 */
export function ClinicalForm({ visit, stale, onSaved, registerHandle }: {
  visit: VisitDetail;
  stale: boolean;
  onSaved: () => void;
  registerHandle: (handle: ClinicalFormHandle | null) => void;
}) {
  const t = useTranslations("visit");
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<MutationReceipt>(visit);
  const [draft, setDraft] = useState<ClinicalDraft>(() => draftFromVisit(visit));
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const firstField = useRef<HTMLTextAreaElement>(null);
  const settled = useRef<((saved: boolean, unknown?: boolean) => void) | null>(null);
  const unknownNotified = useRef(false);
  const formId = useId();
  const terminal = visit.status !== "In Examination";
  const dirty = hasUnsavedClinical(visit, draft);
  // Stale (unrevalidated) facts keep the draft mounted but block saving.
  const locked = recovery.locked || command.pending || stale;

  const baseline = useRef(visit);
  useEffect(() => {
    // Adopt a refreshed baseline only when no unsaved draft would be lost;
    // a conflict refetch must not silently discard same-authority work.
    if (!hasUnsavedClinical(baseline.current, draft)) setDraft(draftFromVisit(visit));
    baseline.current = visit;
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

  function save(onSettled?: (saved: boolean, unknown?: boolean) => void) {
    const changed = changedClinicalFields(visit, draft);
    if (Object.keys(changed).length === 0) { onSettled?.(true); return; }
    if (recovery.isLocked() || command.pending || stale) { onSettled?.(false); return; }
    settled.current = onSettled ?? null;
    unknownNotified.current = false;
    setNotice(null);
    command.send("PATCH", `/api/visits/${visit.visit_id}`, {
      ...changed, expected_visit_revision: visit.visit_revision,
    }, {
      validate: data => readClinicalReceipt(data, visit),
      verifyCurrent: (current, receipt) =>
        current.status === receipt.status &&
        current.visit_revision >= receipt.visit_revision &&
        CLINICAL_FIELDS.every(field =>
          !(field in changed) || (current.clinical?.[field] ?? null) === changed[field]),
      onConfirmed: () => {
        setNotice({ role: "status", key: "clinicalSaved" });
        const callback = settled.current; settled.current = null;
        onSaved();
        callback?.(true);
      },
      onConflict: () => setNotice({ role: "alert", key: "conflict" }),
      onDefinitiveError: error => {
        setNotice({ role: "alert",
          key: error instanceof ApiError && error.status === 409 ? "conflict" : "actionFailed" });
        const callback = settled.current; settled.current = null;
        callback?.(false);
      },
    });
  }

  useEffect(() => {
    registerHandle({
      dirty,
      save: onSettled => save(onSettled),
      discard: () => { setDraft(draftFromVisit(visit)); setNotice(null); },
      focusEditor: () => firstField.current?.focus(),
    });
    return () => registerHandle(null);
    // The handle must always close over the current draft and visit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, draft, visit, command.pending, stale]);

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
    <form aria-busy={command.pending} onSubmit={event => { event.preventDefault(); save(); }}>
      <div className={styles.fields}>
        {CLINICAL_FIELDS.map((field, index) => <div className={styles.field} key={field}>
          <label htmlFor={`${formId}-${field}`}>{t(`fields.${field}`)}</label>
          <textarea id={`${formId}-${field}`} ref={index === 0 ? firstField : undefined}
            dir="auto" value={draft[field]} disabled={locked}
            onChange={event => {
              if (recovery.isLocked()) return;
              setDraft(previous => ({ ...previous, [field]: event.target.value }));
            }} />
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
