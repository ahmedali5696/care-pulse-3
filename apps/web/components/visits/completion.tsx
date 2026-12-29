"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { formatCairoInstant } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import type { ClinicalFormHandle } from "./clinical-form";
import {
  readTerminalReceipt, terminalRevisions, validReason,
  type MutationReceipt, type VisitDetail,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

type TerminalIntent = "complete" | "cancel";

/**
 * Separate completion and exceptional-cancellation forms. For the Doctor, an
 * unsaved clinical draft gates either terminal submit behind Save / Discard /
 * Return; the terminal command is never auto-submitted and always needs its
 * own fresh attestation or reason plus a separate submit.
 */
export function CompletionPanel({ visit, doctor, stale, clinicalHandle, refreshVisit, onSettled }: {
  visit: VisitDetail;
  doctor: boolean;
  stale: boolean;
  clinicalHandle: () => ClinicalFormHandle | null;
  refreshVisit: () => Promise<VisitDetail | null>;
  onSettled: () => void;
}) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<MutationReceipt>(visit);
  const [attested, setAttested] = useState(false);
  const [reason, setReason] = useState("");
  const [gate, setGate] = useState<TerminalIntent | null>(null);
  const [gateBusy, setGateBusy] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const attestationRef = useRef<HTMLInputElement>(null);
  const reasonRef = useRef<HTMLInputElement>(null);
  const gateHeading = useRef<HTMLHeadingElement>(null);
  const formId = useId();
  // Stale (unrevalidated) facts block every terminal action.
  const locked = recovery.locked || command.pending || stale;

  useEffect(() => { if (gate) gateHeading.current?.focus(); }, [gate]);
  const gateRef = useRef<TerminalIntent | null>(null);
  useEffect(() => { gateRef.current = gate; }, [gate]);
  const revisionKey = `${visit.visit_revision}:${visit.appointment_revision}`;
  const seenRevision = useRef(revisionKey);
  useEffect(() => {
    // Fresh facts require fresh terminal confirmation.
    if (seenRevision.current !== revisionKey) {
      seenRevision.current = revisionKey;
      setAttested(false);
      setReason("");
    }
  }, [revisionKey]);

  function dispatch(intent: TerminalIntent) {
    const completing = intent === "complete";
    setNotice(null);
    setFieldError(null);
    command.send("POST",
      `/api/visits/${visit.visit_id}/${completing ? "complete" : "cancel-exceptional"}`,
      completing
        ? { ...terminalRevisions(visit), examination_occurred: true }
        : { ...terminalRevisions(visit), reason: reason.trim() },
      {
        validate: data => readTerminalReceipt(data, visit, completing),
        verifyCurrent: (current, receipt) =>
          current.status === receipt.status &&
          current.appointment_revision >= receipt.appointment_revision &&
          (!completing || current.completion_attestation !== null),
        onConfirmed: () => {
          setNotice({ role: "status",
            key: completing ? "completedOutcome" : "cancelledOutcome" });
          setAttested(false);
          setReason("");
          onSettled();
        },
        onConflict: () => { setNotice({ role: "alert", key: "conflict" }); onSettled(); },
        onDefinitiveError: error => {
          // Draft attestation/reason stay entered for correction.
          setNotice({ role: "alert",
            key: error instanceof ApiError && error.status === 409 ? "conflict" : "actionFailed" });
          if (error instanceof ApiError && error.status === 409) onSettled();
        },
      });
  }

  function attempt(intent: TerminalIntent) {
    if (locked) return;
    if (doctor && clinicalHandle()?.dirty) { setGate(intent); return; }
    if (intent === "complete" && !attested) {
      setFieldError("attestationRequired");
      attestationRef.current?.focus();
      return;
    }
    if (intent === "cancel" && !validReason(reason)) {
      setFieldError("cancelReasonRequired");
      reasonRef.current?.focus();
      return;
    }
    dispatch(intent);
  }

  async function continueAfterGate() {
    // Fresh target, state and authority checks before the confirmation opens.
    const fresh = await refreshVisit();
    setGateBusy(false);
    if (!fresh || fresh.status !== "In Examination" ||
        fresh.visit_id !== visit.visit_id ||
        fresh.appointment_id !== visit.appointment_id ||
        fresh.patient_id !== visit.patient_id) {
      setGate(null);
      setNotice({ role: "alert", key: "conflict" });
      return;
    }
    setGate(null);
    setAttested(false);
    setReason("");
    setFieldError(null);
    requestAnimationFrame(() => {
      if (gate === "complete") attestationRef.current?.focus();
      else reasonRef.current?.focus();
    });
  }

  function saveAndContinue() {
    const handle = clinicalHandle();
    if (!handle || gateBusy) return;
    setGateBusy(true);
    handle.save((saved, unknown) => {
      if (!saved) {
        setGateBusy(false);
        setNotice({ role: "alert", key: "saveFailedStay" });
        return;
      }
      if (gateRef.current === null) return;
      void continueAfterGate();
    });
  }

  function discardAndContinue() {
    if (gateBusy || recovery.isLocked() || stale) return;
    clinicalHandle()?.discard();
    setGateBusy(true);
    void continueAfterGate();
  }

  if (visit.status !== "In Examination") {
    const attestation = visit.completion_attestation;
    return <section className={styles.panel} aria-labelledby={`${formId}-outcome`}>
      <h2 id={`${formId}-outcome`} tabIndex={-1}>{t("terminalOutcome")}</h2>
      <p role="status" className={styles.status}>
        {t(visit.status === "Completed" ? "completedOutcome" : "cancelledOutcome")}
      </p>
      {attestation && <dl className={styles.details}>
        <div><dt>{t("completedBy")}</dt>
          <dd>{t.has(`values.${attestation.actor_role}`)
            ? t(`values.${attestation.actor_role}`) : attestation.actor_role}</dd></div>
        <div><dt>{t("completedAt")}</dt>
          <dd className={styles.numeric}>{formatCairoInstant(attestation.completed_at, locale)}</dd></div>
      </dl>}
    </section>;
  }

  return <>
    {gate && <section className={styles.panel} aria-labelledby={`${formId}-gate`}>
      <h2 id={`${formId}-gate`} ref={gateHeading} tabIndex={-1}>{t("unsavedTitle")}</h2>
      <p className={styles.muted}>{t("unsavedIntro")}</p>
      <div className={styles.actions}>
        <button type="button" className="button-primary" disabled={gateBusy || recovery.locked || stale}
          onClick={saveAndContinue}>{t("saveAndContinue")}</button>
        <button type="button" className="button-secondary" disabled={gateBusy || recovery.locked || stale}
          onClick={discardAndContinue}>{t("discardAndContinue")}</button>
        <button type="button" className="button-secondary"
          onClick={() => { setGate(null); setGateBusy(false); clinicalHandle()?.focusEditor(); }}>
          {t("returnToEditing")}
        </button>
      </div>
    </section>}
    <section className={styles.panel} aria-labelledby={`${formId}-complete`}>
      <h2 id={`${formId}-complete`} tabIndex={-1}>{t("completionTitle")}</h2>
      <p className={styles.muted}>{t("completionIntro")}</p>
      <p role="status" className={notice?.role === "status" ? styles.status : styles.quietStatus}>
        {notice?.role === "status" ? t(notice.key) : null}
      </p>
      <p role="alert" className={notice?.role === "alert" ? styles.error : styles.quietStatus}>
        {notice?.role === "alert" ? t(notice.key) : null}
      </p>
      <form aria-busy={command.pending}
        onSubmit={event => { event.preventDefault(); attempt("complete"); }}>
        <div className={styles.checkboxField}>
          <input id={`${formId}-attestation`} ref={attestationRef} type="checkbox"
            checked={attested} disabled={locked}
            aria-invalid={fieldError === "attestationRequired" || undefined}
            aria-describedby={fieldError === "attestationRequired" ? `${formId}-attestation-error` : undefined}
            onChange={event => { setAttested(event.target.checked); setFieldError(null); }} />
          <label htmlFor={`${formId}-attestation`}>{t("attestation")}</label>
        </div>
        {fieldError === "attestationRequired" &&
          <p id={`${formId}-attestation-error`} role="alert" className={styles.fieldError}>
            {t("attestationRequired")}</p>}
        <div className={styles.actions}>
          <button type="submit" className="button-primary" disabled={locked}>
            {t(command.pending ? "completing" : "completeAction")}
          </button>
        </div>
      </form>
      {command.unknown && <div>
        <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
        <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
      </div>}
    </section>
    {doctor && <section className={styles.panel} aria-labelledby={`${formId}-cancel`}>
      <h2 id={`${formId}-cancel`} tabIndex={-1}>{t("cancelTitle")}</h2>
      <p className={styles.muted}>{t("cancelIntro")}</p>
      <form aria-busy={command.pending}
        onSubmit={event => { event.preventDefault(); attempt("cancel"); }}>
        <div className={styles.field}>
          <label htmlFor={`${formId}-reason`}>{t("cancelReason")}</label>
          <input id={`${formId}-reason`} ref={reasonRef} dir="auto" type="text"
            value={reason} disabled={locked}
            aria-invalid={fieldError === "cancelReasonRequired" || undefined}
            aria-describedby={fieldError === "cancelReasonRequired" ? `${formId}-reason-error` : undefined}
            onChange={event => { setReason(event.target.value); setFieldError(null); }} />
        </div>
        {fieldError === "cancelReasonRequired" &&
          <p id={`${formId}-reason-error`} role="alert" className={styles.fieldError}>
            {t("cancelReasonRequired")}</p>}
        <div className={styles.actions}>
          <button type="submit" className="button-secondary" disabled={locked}>
            {t(command.pending ? "cancelling" : "cancelAction")}
          </button>
        </div>
      </form>
    </section>}
  </>;
}
