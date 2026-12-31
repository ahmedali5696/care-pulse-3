"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { formatCairoDate } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import {
  canonicalDate, decisionControlKey, guardAllowsDispatch, guardMatchesVisit,
  readDecisionReceipt, validReason,
  type DecisionControl, type DecisionReceipt, type VisitDetail, type VisitSnapshotGuard,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

type DecisionKind = "DEFAULT" | "OPTED_OUT" | "DEADLINE";

/**
 * Follow-up source decision from the authorized Appointment decision_control.
 * DEFAULT reason is optional; OPTED_OUT/DEADLINE require a reason and
 * DEADLINE a Cairo date on or after completion. The server can_revise flag
 * governs who may revise (Doctor-only genuine restriction).
 */
export function FollowupDecisions({ visit, control, stale, onSettled, guard, onDefinitiveDenial }: {
  visit: VisitDetail;
  control: DecisionControl | null;
  stale: boolean;
  onSettled: () => void;
  guard: VisitSnapshotGuard;
  onDefinitiveDenial: () => void;
}) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<DecisionReceipt>(visit, guard, onDefinitiveDenial);
  const [kind, setKind] = useState<DecisionKind>("DEFAULT");
  const [reason, setReason] = useState("");
  const [deadline, setDeadline] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const reasonRef = useRef<HTMLInputElement>(null);
  const deadlineRef = useRef<HTMLInputElement>(null);
  const formId = useId();
  // Stale (unrevalidated) facts block decision submits.
  const locked = recovery.locked || command.pending || stale;

  const diverged = useRef(false);
  const syncedControl = useRef("");
  // Decision facts the retained intent was last reviewed against,
  // recorded synchronously from the page guard on every user touch.
  const reviewedKey = useRef("");
  function touchDecision() {
    diverged.current = true;
    reviewedKey.current = guard.sourceDecisionKey;
    setNeedsReview(false);
  }
  const [needsReview, setNeedsReview] = useState(false);
  useEffect(() => {
    if (!control) return;
    // Coherence identity covers every revision domain the submit freezes:
    // a refreshed restriction or policy revision must not ride along with
    // stale entered intent.
    const identity = decisionControlKey(control);
    if (syncedControl.current === identity) return;
    const firstSync = syncedControl.current === "";
    syncedControl.current = identity;
    // Adopt refreshed server values only when the user has not diverged;
    // a settled save clears divergence through the notice path below. A
    // diverged form keeps its entered values for fresh review and is told
    // the facts changed instead of blindly submitting stale revisions.
    if (!diverged.current && ["DEFAULT", "OPTED_OUT", "DEADLINE"].includes(control.kind)) {
      reviewedKey.current = identity;
      setKind(control.kind as DecisionKind);
      setDeadline(control.deadline_date ?? "");
    } else if (diverged.current && !firstSync) {
      // Retained intent must be explicitly re-reviewed against the new
      // facts before it may submit; it never silently rebinds to the
      // newly fetched revision tokens.
      setNeedsReview(true);
      setNotice({ role: "alert", key: "conflict" });
    }
  }, [control]);

  if (!control || control.source_visit_id !== visit.visit_id ||
      control.completion_local_date === null || control.kind === "ANCESTRY_UNKNOWN") {
    return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
      <h2 id={`${formId}-title`} tabIndex={-1}>{t("decisionTitle")}</h2>
      <p className={styles.muted}>{t("decisionUnavailable")}</p>
      {command.unknown && <div>
        <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
        <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
      </div>}
    </section>;
  }

  const completionDate = control.completion_local_date;
  const doctorRestriction = control.actor_role === "DOCTOR_OWNER" &&
    (control.kind === "OPTED_OUT" || control.kind === "DEADLINE");

  function submit() {
    if (locked || !control!.can_revise) return;
    // Synchronous fresh-review fence: retained intent may submit only
    // against the decision facts it was reviewed under, read from the
    // page guard (updated at publication, before effects/renders). A
    // not-yet-synced control or a diverged intent reviewed under older
    // facts is blocked instead of silently rebinding to fresh tokens.
    const reviewedAgainst = diverged.current
      ? reviewedKey.current
      : syncedControl.current;
    if (needsReview || reviewedAgainst !== guard.sourceDecisionKey ||
        !guardAllowsDispatch(guard, guard.generation) ||
        !guardMatchesVisit(guard, visit)) {
      setNotice({ role: "alert", key: "conflict" });
      setNeedsReview(true);
      reasonRef.current?.focus();
      return;
    }
    // Cross-check Visit, source-decision and policy revision domains
    // agree before freezing tokens for dispatch.
    if (control!.visit_revision !== visit.visit_revision ||
        control!.source_decision_revision !== visit.source_decision_revision ||
        control!.followup_revision !== visit.followup_revision ||
        control!.source_visit_id !== visit.visit_id) {
      setNotice({ role: "alert", key: "conflict" });
      onSettled();
      return;
    }
    if (kind !== "DEFAULT" && !validReason(reason)) {
      setFieldError("decisionReasonRequired");
      reasonRef.current?.focus();
      return;
    }
    if (kind === "DEADLINE" &&
        (!canonicalDate(deadline) || deadline < completionDate)) {
      setFieldError("decisionDeadlineRequired");
      deadlineRef.current?.focus();
      return;
    }
    setFieldError(null);
    setNotice(null);
    const decision: Record<string, unknown> = { kind };
    if (kind === "DEADLINE") decision.deadline_date = deadline;
    if (reason.trim()) decision.reason = reason.trim();
    command.send("PATCH", `/api/visits/${visit.visit_id}`, {
      followup_decision: decision,
      expected_visit_revision: visit.visit_revision,
      expected_source_decision_revision: control!.source_decision_revision,
      expected_followup_revision: control!.followup_revision,
    }, {
      validate: data => readDecisionReceipt(data, visit.visit_id, kind, {
        sourceDecisionRevision: control!.source_decision_revision,
        visitRevision: visit.visit_revision,
        followupRevision: control!.followup_revision,
      }),
      verifyCurrent: (current, receipt) =>
        current.source_decision_revision !== null &&
        current.source_decision_revision >= receipt.source_decision_revision,
      onConfirmed: () => {
        diverged.current = false;
        reviewedKey.current = decisionControlKey(control);
        setNeedsReview(false);
        setNotice({ role: "status", key: "decisionSaved" });
        setReason("");
        onSettled();
      },
      onConflict: () => { setNotice({ role: "alert", key: "conflict" }); onSettled(); },
      onDefinitiveError: error => {
        setNotice({ role: "alert",
          key: error instanceof ApiError && error.status === 409 ? "conflict" : "actionFailed" });
        if (error instanceof ApiError && error.status === 409) onSettled();
      },
    });
  }

  return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
    <h2 id={`${formId}-title`} tabIndex={-1}>{t("decisionTitle")}</h2>
    <p className={styles.muted}>{t("decisionIntro")}</p>
    <dl className={styles.details}>
      <div><dt>{t("completionDate")}</dt>
        <dd className={styles.numeric}>{formatCairoDate(completionDate, locale)}</dd></div>
      <div><dt>{t("currentDecision")}</dt>
        <dd>{control.kind === "NO_DECISION" ? t("noDecision")
          : t.has(`values.${control.kind}`) ? t(`values.${control.kind}`) : control.kind}
          {control.deadline_date &&
            <> · <span className={styles.numeric}>
              {formatCairoDate(control.deadline_date, locale)}</span></>}
          {doctorRestriction && <> · {t("doctorRestriction")}</>}</dd></div>
      {control.actor_role && <div><dt>{t("decisionActor")}</dt>
        <dd>{t.has(`values.${control.actor_role}`)
          ? t(`values.${control.actor_role}`) : control.actor_role}</dd></div>}
    </dl>
    <p role="status" className={notice?.role === "status" ? styles.status : styles.quietStatus}>
      {notice?.role === "status" ? t(notice.key) : null}
    </p>
    <p role="alert" className={notice?.role === "alert" ? styles.error : styles.quietStatus}>
      {notice?.role === "alert" ? t(notice.key) : null}
    </p>
    {!control.can_revise
      ? <p className={styles.muted}>{t("decisionReadOnly")}</p>
      : <form aria-busy={command.pending}
          onSubmit={event => { event.preventDefault(); submit(); }}>
          <div className={styles.fields}>
            <div className={styles.field}>
              <label htmlFor={`${formId}-kind`}>{t("decisionKind")}</label>
              <select id={`${formId}-kind`} value={kind} disabled={locked}
                onChange={event => { touchDecision(); setKind(event.target.value as DecisionKind); setFieldError(null); }}>
                <option value="DEFAULT">{t("values.DEFAULT")}</option>
                <option value="OPTED_OUT">{t("values.OPTED_OUT")}</option>
                <option value="DEADLINE">{t("values.DEADLINE")}</option>
              </select>
            </div>
            {kind === "DEADLINE" && <div className={styles.field}>
              <label htmlFor={`${formId}-deadline`}>{t("decisionDeadline")}</label>
              <input id={`${formId}-deadline`} ref={deadlineRef} type="date"
                value={deadline} min={completionDate} disabled={locked}
                aria-invalid={fieldError === "decisionDeadlineRequired" || undefined}
                aria-describedby={`${formId}-deadline-hint`}
                onChange={event => { touchDecision(); setDeadline(event.target.value); setFieldError(null); }} />
              <span id={`${formId}-deadline-hint`} className={styles.muted}>
                {t("decisionDeadlineHint", { date: formatCairoDate(completionDate, locale) })}</span>
            </div>}
            <div className={styles.field}>
              <label htmlFor={`${formId}-reason`}>
                {t(kind === "DEFAULT" ? "decisionReasonOptional" : "decisionReason")}</label>
              <input id={`${formId}-reason`} ref={reasonRef} dir="auto" type="text"
                value={reason} disabled={locked}
                aria-invalid={fieldError === "decisionReasonRequired" || undefined}
                onChange={event => { touchDecision(); setReason(event.target.value); setFieldError(null); }} />
            </div>
          </div>
          {fieldError && <p role="alert" className={styles.fieldError}>{t(fieldError)}</p>}
          <div className={styles.actions}>
            <button type="submit" className="button-primary" disabled={locked}>
              {t("saveDecision")}
            </button>
          </div>
        </form>}
    {command.unknown && <div>
      <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
      <button type="button" className="button-secondary" disabled={command.pending}
        onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
    </div>}
  </section>;
}
