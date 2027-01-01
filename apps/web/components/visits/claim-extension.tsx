"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, bindProtectedRequest, type ApiEnvelope } from "../../lib/api";
import { formatCairoDate } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import {
  DeniedTargetError, canonicalDate, corroboratedTerminalTransition, extensionSettlement,
  guardAllowsDispatch, readAppointmentContext, readExtensionReceipt, readVisitDetail,
  sourceAppointmentCoherent, validReason,
  type AppointmentContext, type ExtensionReceipt, type VisitDetail, type VisitSnapshotGuard,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

type FrozenSelection = {
  visit: VisitDetail; target: AppointmentContext; claimId: string;
  frozenApproved: string | null; doctor: boolean;
};
type ProtectedRequest = ReturnType<typeof bindProtectedRequest>;

function sameSource(current: VisitDetail, expected: VisitDetail): boolean {
  return current.appointment_id === expected.appointment_id &&
    current.patient_id === expected.patient_id &&
    current.doctor_staff_id === expected.doctor_staff_id &&
    current.service_date === expected.service_date;
}

function sameSelectedIdentity(expected: FrozenSelection, target: AppointmentContext): boolean {
  const control = target.followup_control;
  return target.service_type === "FOLLOW_UP" &&
    control?.claim_id === expected.claimId &&
    control?.source_visit_id === expected.visit.visit_id &&
    target.patient_id === expected.visit.patient_id &&
    target.doctor_staff_id === expected.visit.doctor_staff_id;
}

/**
 * Fresh source/target preflight pair: the exact source Visit, its owning
 * Appointment, and the selected target Appointment, all re-read under the
 * captured authority before the first POST is frozen.
 */
async function readPreflightPair(
  expected: FrozenSelection, signal: AbortSignal, request: ProtectedRequest,
): Promise<{ visit: VisitDetail; sourceAppointment: AppointmentContext; target: AppointmentContext }> {
  const { data: source } = await request<ApiEnvelope<unknown>>(
    `/api/visits/${expected.visit.visit_id}`, { signal });
  const visit = readVisitDetail(source, expected.visit.visit_id, expected.doctor);
  if (!sameSource(visit, expected.visit) || visit.status !== "Completed") {
    throw new DeniedTargetError();
  }
  const { data: owning } = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${visit.appointment_id}`, { signal });
  const sourceAppointment = readAppointmentContext(owning, visit.appointment_id);
  if (sourceAppointment.patient_id !== visit.patient_id ||
      sourceAppointment.doctor_staff_id !== visit.doctor_staff_id ||
      sourceAppointment.service_date !== visit.service_date) {
    throw new DeniedTargetError();
  }
  const { data } = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${expected.target.id}`, { signal });
  const target = readAppointmentContext(data, expected.target.id);
  if (!sameSelectedIdentity(expected, target) || target.service_type !== "FOLLOW_UP") {
    throw new DeniedTargetError();
  }
  // A frozen-deadline inconsistency is not identity denial here: the
  // caller's material-change check refuses dispatch and refreshes instead.
  return { visit, sourceAppointment, target };
}

async function readFrozenPair(
  expected: FrozenSelection, signal: AbortSignal, request: ProtectedRequest,
): Promise<{ visit: VisitDetail; sourceAppointment: AppointmentContext; target: AppointmentContext }> {
  const { data: source } = await request<ApiEnvelope<unknown>>(
    `/api/visits/${expected.visit.visit_id}`, { signal });
  const visit = readVisitDetail(source, expected.visit.visit_id, expected.doctor);
  if (!sameSource(visit, expected.visit) || visit.status !== "Completed") {
    throw new DeniedTargetError();
  }
  const { data: owning } = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${visit.appointment_id}`, { signal });
  const sourceAppointment = readAppointmentContext(owning, visit.appointment_id);
  if (sourceAppointment.patient_id !== visit.patient_id ||
      sourceAppointment.doctor_staff_id !== visit.doctor_staff_id ||
      sourceAppointment.service_date !== visit.service_date) {
    throw new DeniedTargetError();
  }
  const { data } = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${expected.target.id}`, { signal });
  const target = readAppointmentContext(data, expected.target.id);
  // Identity/linkage is always required. Dedicated current evidence is
  // required only when present: a lawful terminal target intentionally
  // carries null dedicated evidence, and settlement (not this read) decides
  // historical corroboration. A frozen-deadline inconsistency likewise
  // settles as unresolved in the caller, never as identity denial here.
  if (!sameSelectedIdentity(expected, target)) throw new DeniedTargetError();
  return { visit, sourceAppointment, target };
}

type ExtensionInput = {
  visit: VisitDetail; target: AppointmentContext; control: NonNullable<AppointmentContext["followup_control"]>;
  claimId: string; deadline: string; reason: string; doctor: boolean;
};

function frozenExtensionCommand(input: ExtensionInput) {
  const { visit, target, control, claimId, deadline, reason, doctor } = input;
  return {
    expected: {
      visit, target, claimId,
      frozenApproved: control.extension_evidence!.approved_deadline, doctor,
    } satisfies FrozenSelection,
    expectedRevisions: {
      visitId: visit.visit_id, appointmentId: target.id, claimId,
      actorRole: doctor ? "DOCTOR_OWNER" as const : "RECEPTIONIST" as const,
      deadline, claimRevision: control.claim_revision,
      authorizationRevision: control.authorization_revision,
      sourceDecisionRevision: control.source_decision_revision,
      visitRevision: visit.visit_revision,
      followupRevision: control.followup_revision,
      appointmentRevision: target.revision,
    },
    body: {
      appointment_id: target.id,
      extended_deadline: deadline,
      reason: reason.trim(),
      expected_visit_revision: visit.visit_revision,
      expected_claim_revision: control.claim_revision,
      expected_source_decision_revision: control.source_decision_revision,
      expected_followup_revision: control.followup_revision,
      expected_authorization_revision: control.authorization_revision,
      expected_appointment_revision: target.revision,
    },
  };
}

/**
 * Confirmed-claim extension for the Patient History-selected confirmed
 * Appointment. ExtendFollowupV2 carries the confirmed Appointment ID and the
 * current Visit/claim/source/policy/authorization/Appointment revisions;
 * frozen terms and price are server-owned and unchanged.
 */
export function ClaimExtension({
  visit, confirmed, claimId, frozenApprovedDeadline, stale, onSettled, guard, onDefinitiveDenial,
}: {
  visit: VisitDetail;
  confirmed: AppointmentContext | null;
  claimId?: string;
  frozenApprovedDeadline?: string | null;
  stale: boolean;
  onSettled: () => void;
  guard: VisitSnapshotGuard;
  onDefinitiveDenial: () => void;
}) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const { session, signal: sessionSignal, request, recovery } = useProtectedSession();
  const command = useVisitCommand<ExtensionReceipt>(visit, guard, onDefinitiveDenial);
  const [reason, setReason] = useState("");
  const [deadline, setDeadline] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const [preflighting, setPreflighting] = useState(false);
  const preflightLock = useRef(false);
  const preflightController = useRef<AbortController | null>(null);
  // Abandoning the form (navigation/unmount) fences any in-flight preflight:
  // after the await the submit rechecks this signal before freezing/dispatch.
  useEffect(() => () => preflightController.current?.abort(), []);
  const reasonRef = useRef<HTMLInputElement>(null);
  const deadlineRef = useRef<HTMLInputElement>(null);
  const formId = useId();
  // Stale (unrevalidated) facts and an in-flight preflight block submits.
  const locked = recovery.locked || command.pending || stale || preflighting;
  const control = confirmed?.followup_control ?? null;
  const evidence = control?.extension_evidence ?? null;
  const selected = !!confirmed && !!control && !!evidence && !!claimId &&
    control.claim_id === claimId &&
    control.source_visit_id === visit.visit_id &&
    confirmed.service_type === "FOLLOW_UP" &&
    ["Booked", "Waiting", "In Examination"].includes(confirmed.status) &&
    confirmed.patient_id === visit.patient_id &&
    confirmed.doctor_staff_id === visit.doctor_staff_id &&
    (frozenApprovedDeadline === undefined ||
     evidence.approved_deadline === frozenApprovedDeadline);

  // Legitimate recovery stays reachable even when the current extension
  // form is unavailable (selection or evidence lost on a later refresh).
  const unknownRecovery = command.unknown ? <div>
    <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
    <button type="button" className="button-secondary" disabled={command.pending}
      onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
  </div> : null;

  if (!confirmed) {
    return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
      <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
      <p className={styles.muted}>{t("extensionSelectViaHistory")}</p>
      {unknownRecovery}
    </section>;
  }
  if (!selected || control === null || evidence === null || claimId === undefined) {
    // A corroborated terminal target keeps the retained claim identity;
    // after historical settlement the settled feedback must survive the
    // legitimate terminal refresh instead of obsolete eligibility copy.
    const historicalSettled = !!confirmed && !!control && !!claimId &&
      control.claim_id === claimId &&
      control.source_visit_id === visit.visit_id &&
      ["Completed", "Cancelled", "No-show"].includes(confirmed.status) &&
      notice?.key === "extensionHistoricalSettled";
    return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
      <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
      <p role={historicalSettled ? "status" : "alert"}
        className={historicalSettled ? styles.status : styles.error}>
        {t(historicalSettled
          ? "extensionHistoricalSettled"
          : control && !evidence ? "extensionUnavailableEvidence" : "extensionUnavailable")}
      </p>
      {unknownRecovery}
    </section>;
  }

  const doctor = session.role === "DOCTOR_OWNER";
  const effectiveDeadline = evidence.effective_deadline;
  const doctorRestriction = control.decision_actor_role === "DOCTOR_OWNER" &&
    (control.decision_kind === "OPTED_OUT" || control.decision_kind === "DEADLINE");
  const doctorCap = !doctor && control.decision_kind === "DEADLINE" &&
    control.decision_actor_role === "DOCTOR_OWNER" ? control.decision_deadline_date : null;

  async function submit() {
    if (locked || preflightLock.current || !control!.can_extend ||
        !guardAllowsDispatch(guard, guard.generation)) return;
    if (!validReason(reason)) {
      setFieldError("extensionReasonRequired");
      reasonRef.current?.focus();
      return;
    }
    if (!canonicalDate(deadline) || deadline <= effectiveDeadline ||
        (doctorCap !== null && deadline > doctorCap)) {
      setFieldError("extensionDeadlineRequired");
      deadlineRef.current?.focus();
      return;
    }
    setFieldError(null);
    setNotice(null);
    // Synchronous single-flight preflight: capture the rendered selection
    // and authority, re-read the exact source Visit and target Appointment,
    // and only then freeze the command. A failed or abandoned preflight
    // dispatches no POST and creates no recoverable write entry.
    preflightLock.current = true;
    setPreflighting(true);
    const capturedGeneration = guard.generation;
    const submittedDeadline = deadline;
    const submittedReason = reason;
    const rendered = frozenExtensionCommand({
      visit, target: confirmed!, control: control!, claimId: claimId!,
      deadline: submittedDeadline, reason: submittedReason, doctor,
    });
    const renderedExpected = rendered.expected;
    const controller = new AbortController();
    preflightController.current = controller;
    try {
      const signal = AbortSignal.any([sessionSignal, controller.signal, AbortSignal.timeout(15_000)]);
      const fresh = await readPreflightPair(renderedExpected, signal, request);
      if (sessionSignal.aborted || controller.signal.aborted) return;
      // Synchronous generation fence, checked in both response orderings:
      // a refresh beginning during this preflight steps the guard
      // generation before its first await, so whether the preflight
      // response or the refresh publication lands first, dispatch is
      // refused here and no recovery entry is created. A fresh explicit
      // submit against the newly published generation is required.
      if (!guardAllowsDispatch(guard, capturedGeneration)) {
        if (!guard.revalidating) {
          setNotice({ role: "alert", key: "conflict" });
          onSettled();
        }
        return;
      }
      const freshControl = fresh.target.followup_control;
      const freshEvidence = freshControl?.extension_evidence ?? null;
      const freshDoctorCap = !doctor && freshControl?.decision_kind === "DEADLINE" &&
        freshControl.decision_actor_role === "DOCTOR_OWNER"
        ? freshControl.decision_deadline_date : null;
      const material =
        freshControl === null || freshEvidence === null || !freshControl.can_extend ||
        !["Booked", "Waiting", "In Examination"].includes(fresh.target.status) ||
        !sourceAppointmentCoherent(fresh.sourceAppointment, fresh.visit) ||
        fresh.visit.visit_revision !== rendered.expectedRevisions.visitRevision ||
        freshControl.claim_revision !== rendered.expectedRevisions.claimRevision ||
        freshControl.authorization_revision !== rendered.expectedRevisions.authorizationRevision ||
        freshControl.source_decision_revision !== rendered.expectedRevisions.sourceDecisionRevision ||
        freshControl.followup_revision !== rendered.expectedRevisions.followupRevision ||
        fresh.target.revision !== rendered.expectedRevisions.appointmentRevision ||
        freshControl.visit_revision !== fresh.visit.visit_revision ||
        freshControl.source_decision_revision !== fresh.visit.source_decision_revision ||
        freshControl.followup_revision !== fresh.visit.followup_revision ||
        freshEvidence.approved_deadline !== renderedExpected.frozenApproved ||
        (freshControl.approved_deadline !== null &&
         freshControl.approved_deadline !== renderedExpected.frozenApproved) ||
        submittedDeadline <= freshEvidence.effective_deadline ||
        (freshDoctorCap !== null && submittedDeadline > freshDoctorCap);
      if (material) {
        // Verified facts changed since render: publish them through the
        // parent refresh and require a new explicit submit. Zero POST.
        setNotice({ role: "alert", key: "conflict" });
        onSettled();
        return;
      }
      // Freeze the exact selection and six-token revision set at dispatch.
      const frozen = frozenExtensionCommand({
        visit: fresh.visit, target: fresh.target, control: freshControl,
        claimId: renderedExpected.claimId, deadline: submittedDeadline,
        reason: submittedReason, doctor,
      });
      const expected = frozen.expected;
      command.send("POST", `/api/visits/${visit.visit_id}/extend-followup`, frozen.body, {
        validate: data => readExtensionReceipt(data, frozen.expectedRevisions),
        reconcileSelection: async (signal, request) => {
          const frozen = await readFrozenPair(expected, signal, request);
          if (!sourceAppointmentCoherent(frozen.sourceAppointment, frozen.visit)) {
            throw new ApiError(503, "UNAVAILABLE");
          }
          // Contradictory dedicated evidence stays unresolved without a
          // replay; identity/linkage denial above remains definitive.
          const frozenEvidence = frozen.target.followup_control?.extension_evidence ?? null;
          if (frozenEvidence !== null &&
              frozenEvidence.approved_deadline !== expected.frozenApproved) {
            throw new ApiError(503, "UNAVAILABLE");
          }
          // A terminal target may be replayed against only with a
          // corroborated lawful transition from the frozen revisions; any
          // other terminal observation stays unresolved without a replay.
          if (["Completed", "Cancelled", "No-show"].includes(frozen.target.status) &&
              !corroboratedTerminalTransition(
                frozen.target,
                expected.target.followup_control!.claim_revision,
                expected.target.revision)) {
            throw new ApiError(503, "UNAVAILABLE");
          }
        },
        verifyEvidence: async (receipt, signal, request) => {
          const { visit: currentVisit, target: currentTarget, sourceAppointment } =
            await readFrozenPair(expected, signal, request);
          if (!sourceAppointmentCoherent(sourceAppointment, currentVisit)) {
            throw new ApiError(503, "UNAVAILABLE");
          }
          const outcome = extensionSettlement({
            visit: currentVisit, target: currentTarget, claimId: expected.claimId,
            frozenApprovedDeadline: expected.frozenApproved, receipt,
          });
          if (outcome === "unresolved") throw new ApiError(503, "UNAVAILABLE");
          return outcome === "historical"
            ? { kind: "extension-historical", visitId: currentVisit.visit_id,
                status: currentTarget.status, serviceDate: currentTarget.service_date }
            : { kind: "visit", visitId: currentVisit.visit_id,
                status: currentVisit.status, serviceDate: currentVisit.service_date };
        },
        onConfirmed: (_receipt, verified) => {
          setNotice({ role: "status",
            key: verified.kind === "extension-historical"
              ? "extensionHistoricalSettled" : "extensionSaved" });
          setReason("");
          setDeadline("");
          onSettled();
        },
        onConflict: () => { setNotice({ role: "alert", key: "conflict" }); onSettled(); },
        onDefinitiveError: error => {
          setNotice({ role: "alert",
            key: error instanceof ApiError && error.status === 409 ? "conflict" : "actionFailed" });
          if (error instanceof ApiError && error.status === 409) onSettled();
        },
      });
    } catch (error) {
      // Failed/abandoned preflight: zero POST, no recoverable write entry.
      // Definitive linkage/authority denial clears the protected workspace;
      // a 409 refreshes verified facts; transient failure keeps the rendered
      // facts for a fresh explicit submit.
      if (!sessionSignal.aborted && !controller.signal.aborted) {
        // Same generation fence as the success path: a delayed denial from
        // a superseded preflight cannot clear the newer verified workspace.
        if (!guardAllowsDispatch(guard, capturedGeneration)) return;
        const definitive = error instanceof DeniedTargetError ||
          (error instanceof ApiError && [401, 403, 404].includes(error.status));
        if (definitive) {
          onDefinitiveDenial();
        } else if (error instanceof ApiError && error.status === 409) {
          setNotice({ role: "alert", key: "conflict" });
          onSettled();
        } else {
          setNotice({ role: "alert", key: "actionFailed" });
        }
      }
    } finally {
      if (preflightController.current === controller) preflightController.current = null;
      preflightLock.current = false;
      setPreflighting(false);
    }
  }

  return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
    <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
    <p className={styles.muted}>{t("extensionIntro")}</p>
    <dl className={styles.details}>
      <div><dt>{t("confirmedAppointment")}</dt>
        <dd className={styles.numeric}>
          {formatCairoDate(confirmed.service_date, locale)} · {t("bookingNumber")} {confirmed.number}
        </dd></div>
      {evidence.approved_deadline && <div><dt>{t("approvedDeadline")}</dt>
        <dd className={styles.numeric}>{formatCairoDate(evidence.approved_deadline, locale)}</dd></div>}
      <div><dt>{t("effectiveDeadline")}</dt>
        <dd className={styles.numeric}>{formatCairoDate(evidence.effective_deadline, locale)}</dd></div>
      {evidence.latest_extension && <div><dt>{t("latestExtension")}</dt>
        <dd className={styles.numeric}>
          {formatCairoDate(evidence.latest_extension.extended_deadline, locale)}</dd></div>}
      <div><dt>{t("currentDecision")}</dt>
        <dd>{t.has(`values.${control.decision_kind}`)
          ? t(`values.${control.decision_kind}`) : control.decision_kind}
          {control.decision_deadline_date &&
            <> · <span className={styles.numeric}>
              {formatCairoDate(control.decision_deadline_date, locale)}</span></>}
          {doctorRestriction && <> · {t("doctorRestriction")}</>}</dd></div>
    </dl>
    <p role="status" className={notice?.role === "status" ? styles.status : styles.quietStatus}>
      {notice?.role === "status" ? t(notice.key) : null}
    </p>
    <p role="alert" className={notice?.role === "alert" ? styles.error : styles.quietStatus}>
      {notice?.role === "alert" ? t(notice.key) : null}
    </p>
    {!control.can_extend
      ? <p className={styles.muted}>{t("extensionReadOnly")}</p>
      : <form aria-busy={command.pending}
          onSubmit={event => { event.preventDefault(); submit(); }}>
          <div className={styles.fields}>
            <div className={styles.field}>
              <label htmlFor={`${formId}-deadline`}>{t("extensionDeadline")}</label>
              <input id={`${formId}-deadline`} ref={deadlineRef} type="date"
                value={deadline} disabled={locked}
                aria-invalid={fieldError === "extensionDeadlineRequired" || undefined}
                aria-describedby={`${formId}-deadline-hint`}
                onChange={event => { setDeadline(event.target.value); setFieldError(null); }} />
              <span id={`${formId}-deadline-hint`} className={styles.muted}>
                {t("extensionDeadlineHint")}</span>
            </div>
            <div className={styles.field}>
              <label htmlFor={`${formId}-reason`}>{t("extensionReason")}</label>
              <input id={`${formId}-reason`} ref={reasonRef} dir="auto" type="text"
                value={reason} disabled={locked}
                aria-invalid={fieldError === "extensionReasonRequired" || undefined}
                onChange={event => { setReason(event.target.value); setFieldError(null); }} />
            </div>
          </div>
          {fieldError && <p role="alert" className={styles.fieldError}>{t(fieldError)}</p>}
          <div className={styles.actions}>
            <button type="submit" className="button-primary" disabled={locked}>
              {t("extendAction")}
            </button>
          </div>
        </form>}
    {unknownRecovery}
  </section>;
}
