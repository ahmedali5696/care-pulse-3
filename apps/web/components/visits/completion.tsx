"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { formatCairoInstant } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import type { ClinicalFormHandle } from "./clinical-form";
import {
  guardAllowsDispatch, guardMatchesVisit, readTerminalReceipt, terminalRevisions,
  validReason, visitRevisionKey,
  type MutationReceipt, type VisitDetail, type VisitSnapshotGuard,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

type TerminalIntent = "complete" | "cancel";
type Confirmation = {
  intent: TerminalIntent | null; revisionKey: string; attested: boolean; reason: string;
};
type Continuation = { intent: TerminalIntent; revisionKey: string };
type AuthorizedContinuation = { intent: TerminalIntent; generation: number; revisionKey: string };

/**
 * Separate completion and exceptional-cancellation forms. For the Doctor, an
 * unsaved clinical draft gates either terminal submit behind Save / Discard /
 * Return; the terminal command is never auto-submitted and always needs its
 * own fresh attestation or reason plus a separate submit.
 */
export function CompletionPanel({
  visit, doctor, stale, clinicalHandle, refreshVisit, onSettled, guard, onDefinitiveDenial,
}: {
  visit: VisitDetail;
  doctor: boolean;
  stale: boolean;
  clinicalHandle: () => ClinicalFormHandle | null;
  refreshVisit: () => Promise<{ visit: VisitDetail; complete: boolean } | null>;
  onSettled: () => void;
  guard: VisitSnapshotGuard;
  onDefinitiveDenial: () => void;
}) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<MutationReceipt>(visit, guard, onDefinitiveDenial);
  const [attested, setAttested] = useState(false);
  const [reason, setReason] = useState("");
  const [gate, setGate] = useState<TerminalIntent | null>(null);
  const [gateBusy, setGateBusy] = useState(false);
  // The intent a completed gate continuation authorized; only that terminal
  // confirmation may advance until it is consumed or invalidated.
  const [pendingIntent, setPendingIntent] = useState<TerminalIntent | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const attestationRef = useRef<HTMLInputElement>(null);
  const reasonRef = useRef<HTMLInputElement>(null);
  const gateHeading = useRef<HTMLHeadingElement>(null);
  const formId = useId();
  const revisionKey = visitRevisionKey(visit);
  // One synchronous gate shared by UI affordances and the last dispatch check.
  const continuation = useRef<Continuation | null>(null);
  // Synchronous mirror of the gate-authorized intent: dispatch consults
  // this ref and the page guard, never rendered state alone, so a later
  // refresh (even same-revision or partial) cannot silently arm it.
  const authorizedContinuation = useRef<AuthorizedContinuation | null>(null);
  const continuationSequence = useRef(0);
  const confirmation = useRef<Confirmation | null>(null);
  const seenRevision = useRef(revisionKey);
  // Stale (unrevalidated) facts block every terminal action.
  const locked = recovery.locked || command.pending || stale;
  const actionsLocked = locked || gateBusy || gate !== null;

  function invalidateConfirmation() {
    confirmation.current = null;
    setAttested(false);
    setReason("");
  }

  useEffect(() => { if (gate) gateHeading.current?.focus(); }, [gate]);
  useEffect(() => {
    // Fresh facts require fresh terminal confirmation, except the exact
    // publication a completed gate continuation just authorized.
    if (seenRevision.current !== revisionKey) {
      seenRevision.current = revisionKey;
      invalidateConfirmation();
      const authorized = authorizedContinuation.current;
      if (!authorized || authorized.revisionKey !== revisionKey) {
        authorizedContinuation.current = null;
        setPendingIntent(null);
      }
    }
  }, [revisionKey]);

  function updateConfirmation(patch: Partial<Pick<Confirmation, "attested" | "reason">>) {
    confirmation.current = {
      ...(confirmation.current ?? { intent: null, revisionKey, attested: false, reason: "" }),
      ...patch,
    };
  }

  function dispatch(intent: TerminalIntent) {
    const completing = intent === "complete";
    const current = confirmation.current;
    const authorized = authorizedContinuation.current;
    // Synchronous authorization: a gate-authorized continuation is valid
    // only for its generation and revision key in the page guard; an
    // ordinary dispatch requires the guard to match the rendered visit.
    const guardBlocked = authorized
      ? intent !== authorized.intent ||
        !guardAllowsDispatch(guard, authorized.generation) ||
        guard.visitRevisionKey !== authorized.revisionKey
      : !guardAllowsDispatch(guard, guard.generation) ||
        !guardMatchesVisit(guard, visit);
    if (actionsLocked || guardBlocked || continuation.current !== null || recovery.isLocked() ||
        command.pending || visit.status !== "In Examination" || clinicalHandle()?.dirty ||
        (pendingIntent !== null && intent !== pendingIntent) ||
        !current || current.revisionKey !== revisionKey ||
        (completing ? !current.attested : !validReason(current.reason))) return;
    confirmation.current = { ...current, intent };
    setNotice(null);
    setFieldError(null);
    command.send("POST",
      `/api/visits/${visit.visit_id}/${completing ? "complete" : "cancel-exceptional"}`,
      completing
        ? { ...terminalRevisions(visit), examination_occurred: true }
        : { ...terminalRevisions(visit), reason: current.reason.trim() },
      {
        validate: data => readTerminalReceipt(data, visit, completing),
        verifyCurrent: (currentVisit, receipt) =>
          currentVisit.status === receipt.status &&
          currentVisit.appointment_revision >= receipt.appointment_revision &&
          (!completing || currentVisit.completion_attestation !== null),
        onConfirmed: () => {
          setNotice({ role: "status",
            key: completing ? "completedOutcome" : "cancelledOutcome" });
          invalidateConfirmation();
          authorizedContinuation.current = null;
          setPendingIntent(null);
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

  function enterGate(intent: TerminalIntent) {
    continuationSequence.current++;
    continuation.current = { intent, revisionKey };
    authorizedContinuation.current = null;
    invalidateConfirmation();
    setPendingIntent(null);
    setFieldError(null);
    setGate(intent);
  }

  function attempt(intent: TerminalIntent) {
    if (actionsLocked || continuation.current !== null || recovery.isLocked()) return;
    if (doctor && clinicalHandle()?.dirty) { enterGate(intent); return; }
    if (pendingIntent !== null && intent !== pendingIntent) {
      // Only the gate-authorized intent may advance. A deliberate switch
      // abandons that authorization and requires fresh input plus a new
      // explicit submit; it never dispatches from the stale confirmation.
      authorizedContinuation.current = null;
      setPendingIntent(null);
      invalidateConfirmation();
      if (intent === "complete") attestationRef.current?.focus();
      else reasonRef.current?.focus();
      return;
    }
    const current = confirmation.current;
    if (intent === "complete" && !current?.attested) {
      setFieldError("attestationRequired");
      attestationRef.current?.focus();
      return;
    }
    if (intent === "cancel" && !validReason(current?.reason ?? "")) {
      setFieldError("cancelReasonRequired");
      reasonRef.current?.focus();
      return;
    }
    dispatch(intent);
  }

  async function continueAfterGate(active: Continuation, sequence: number) {
    const result = await refreshVisit();
    if (sequence !== continuationSequence.current || continuation.current !== active) return;
    setGateBusy(false);
    continuation.current = null;
    setGate(null);
    invalidateConfirmation();
    // Only a complete, coherent composed read may arm the confirmation:
    // a stale or partially enriched publication never advances one, and
    // the synchronous authorized record binds generation + revision key.
    const fresh = result?.visit ?? null;
    if (!result?.complete || !fresh || fresh.status !== "In Examination" ||
        fresh.visit_id !== visit.visit_id ||
        fresh.appointment_id !== visit.appointment_id ||
        fresh.patient_id !== visit.patient_id ||
        fresh.doctor_staff_id !== visit.doctor_staff_id ||
        fresh.service_date !== visit.service_date ||
        !guardMatchesVisit(guard, fresh)) {
      authorizedContinuation.current = null;
      setPendingIntent(null);
      setNotice({ role: "alert", key: "conflict" });
      return;
    }
    authorizedContinuation.current = {
      intent: active.intent, generation: guard.generation,
      revisionKey: visitRevisionKey(fresh),
    };
    setPendingIntent(active.intent);
    requestAnimationFrame(() => {
      if (sequence !== continuationSequence.current) return;
      if (active.intent === "complete") attestationRef.current?.focus();
      else reasonRef.current?.focus();
    });
  }

  function saveAndContinue() {
    const active = continuation.current;
    const handle = clinicalHandle();
    if (!active || !handle || gateBusy || recovery.isLocked() || command.pending || stale ||
        !guardAllowsDispatch(guard, guard.generation)) return;
    const sequence = continuationSequence.current;
    setGateBusy(true);
    handle.save((saved, unknown) => {
      if (sequence !== continuationSequence.current || continuation.current !== active) return;
      if (!saved || unknown) {
        setGateBusy(false);
        setNotice({ role: "alert", key: "saveFailedStay" });
        return;
      }
      void continueAfterGate(active, sequence);
    });
  }

  function discardAndContinue() {
    const active = continuation.current;
    if (!active || gateBusy || recovery.isLocked() || command.pending || stale ||
        !guardAllowsDispatch(guard, guard.generation)) return;
    clinicalHandle()?.discard();
    setGateBusy(true);
    void continueAfterGate(active, continuationSequence.current);
  }

  function returnToEditing() {
    continuationSequence.current++;
    continuation.current = null;
    authorizedContinuation.current = null;
    setGate(null);
    setGateBusy(false);
    setPendingIntent(null);
    invalidateConfirmation();
    clinicalHandle()?.focusEditor();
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
      {command.unknown && <div>
        <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
        <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
      </div>}
    </section>;
  }

  return <>
    {gate && <section className={styles.panel} aria-labelledby={`${formId}-gate`}>
      <h2 id={`${formId}-gate`} ref={gateHeading} tabIndex={-1}>{t("unsavedTitle")}</h2>
      <p className={styles.muted}>{t("unsavedIntro")}</p>
      <div className={styles.actions}>
        <button type="button" className="button-primary"
          disabled={gateBusy || recovery.locked || command.pending || stale}
          onClick={saveAndContinue}>{t("saveAndContinue")}</button>
        <button type="button" className="button-secondary"
          disabled={gateBusy || recovery.locked || command.pending || stale}
          onClick={discardAndContinue}>{t("discardAndContinue")}</button>
        <button type="button" className="button-secondary"
          onClick={returnToEditing}>{t("returnToEditing")}</button>
      </div>
    </section>}
    {(pendingIntent === null || pendingIntent === "complete") && <section className={styles.panel} aria-labelledby={`${formId}-complete`}>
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
            checked={attested} disabled={actionsLocked}
            aria-invalid={fieldError === "attestationRequired" || undefined}
            aria-describedby={fieldError === "attestationRequired" ? `${formId}-attestation-error` : undefined}
            onChange={event => {
              setAttested(event.target.checked);
              updateConfirmation({ attested: event.target.checked });
              setFieldError(null);
            }} />
          <label htmlFor={`${formId}-attestation`}>{t("attestation")}</label>
        </div>
        {fieldError === "attestationRequired" &&
          <p id={`${formId}-attestation-error`} role="alert" className={styles.fieldError}>
            {t("attestationRequired")}</p>}
        <div className={styles.actions}>
          <button type="submit" className="button-primary" disabled={actionsLocked}>
            {t(command.pending ? "completing" : "completeAction")}
          </button>
          {pendingIntent === "complete" && <button type="button" className="button-secondary"
            onClick={returnToEditing}>{t("returnToEditing")}</button>}
        </div>
      </form>
      {command.unknown && <div>
        <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
        <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
      </div>}
    </section>}
    {doctor && (pendingIntent === null || pendingIntent === "cancel") && <section className={styles.panel} aria-labelledby={`${formId}-cancel`}>
      <h2 id={`${formId}-cancel`} tabIndex={-1}>{t("cancelTitle")}</h2>
      <p className={styles.muted}>{t("cancelIntro")}</p>
      <form aria-busy={command.pending}
        onSubmit={event => { event.preventDefault(); attempt("cancel"); }}>
        <div className={styles.field}>
          <label htmlFor={`${formId}-reason`}>{t("cancelReason")}</label>
          <input id={`${formId}-reason`} ref={reasonRef} dir="auto" type="text"
            value={reason} disabled={actionsLocked}
            aria-invalid={fieldError === "cancelReasonRequired" || undefined}
            aria-describedby={fieldError === "cancelReasonRequired" ? `${formId}-reason-error` : undefined}
            onChange={event => {
              setReason(event.target.value);
              updateConfirmation({ reason: event.target.value });
              setFieldError(null);
            }} />
        </div>
        {fieldError === "cancelReasonRequired" &&
          <p id={`${formId}-reason-error`} role="alert" className={styles.fieldError}>
            {t("cancelReasonRequired")}</p>}
        <div className={styles.actions}>
          <button type="submit" className="button-secondary" disabled={actionsLocked}>
            {t(command.pending ? "cancelling" : "cancelAction")}
          </button>
          {pendingIntent === "cancel" && <button type="button" className="button-secondary"
            onClick={returnToEditing}>{t("returnToEditing")}</button>}
        </div>
      </form>
    </section>}
  </>;
}
