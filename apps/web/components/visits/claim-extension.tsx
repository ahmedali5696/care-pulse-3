"use client";

import { useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { formatCairoDate } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import {
  canonicalDate, extensionReadbackMatches, readAppointmentContext,
  readExtensionReceipt, validReason,
  type AppointmentContext, type ExtensionReceipt, type VisitDetail,
} from "./visit-model";
import { useVisitCommand } from "./visit-command";
import styles from "./visits.module.css";

/**
 * Confirmed-claim extension for the Patient History-selected confirmed
 * Appointment. ExtendFollowupV2 carries the confirmed Appointment ID and the
 * current Visit/claim/source/policy/authorization/Appointment revisions;
 * frozen terms and price are server-owned and unchanged.
 */
export function ClaimExtension({ visit, confirmed, stale, onSettled }: {
  visit: VisitDetail;
  confirmed: AppointmentContext | null;
  stale: boolean;
  onSettled: () => void;
}) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const { recovery } = useProtectedSession();
  const command = useVisitCommand<ExtensionReceipt>(visit);
  const [reason, setReason] = useState("");
  const [deadline, setDeadline] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ role: "status" | "alert"; key: string } | null>(null);
  const reasonRef = useRef<HTMLInputElement>(null);
  const deadlineRef = useRef<HTMLInputElement>(null);
  const formId = useId();
  // Stale (unrevalidated) facts block extension submits.
  const locked = recovery.locked || command.pending || stale;
  const control = confirmed?.followup_control ?? null;

  if (!confirmed) {
    return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
      <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
      <p className={styles.muted}>{t("extensionSelectViaHistory")}</p>
    </section>;
  }
  if (!control || control.source_visit_id !== visit.visit_id ||
      confirmed.patient_id !== visit.patient_id ||
      confirmed.doctor_staff_id !== visit.doctor_staff_id) {
    return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
      <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
      <p role="alert" className={styles.error}>{t("extensionUnavailable")}</p>
    </section>;
  }

  const currentDeadline = control.current_extension?.extended_deadline ??
    control.approved_deadline;
  const doctorRestriction = control.decision_actor_role === "DOCTOR_OWNER" &&
    (control.decision_kind === "OPTED_OUT" || control.decision_kind === "DEADLINE");

  function submit() {
    if (locked || !control!.can_extend) return;
    if (!validReason(reason)) {
      setFieldError("extensionReasonRequired");
      reasonRef.current?.focus();
      return;
    }
    if (!canonicalDate(deadline) ||
        (currentDeadline !== null && deadline <= currentDeadline)) {
      setFieldError("extensionDeadlineRequired");
      deadlineRef.current?.focus();
      return;
    }
    setFieldError(null);
    setNotice(null);
    command.send("POST", `/api/visits/${visit.visit_id}/extend-followup`, {
      appointment_id: confirmed!.id,
      extended_deadline: deadline,
      reason: reason.trim(),
      expected_visit_revision: visit.visit_revision,
      expected_claim_revision: control!.claim_revision,
      expected_source_decision_revision: control!.source_decision_revision,
      expected_followup_revision: control!.followup_revision,
      expected_authorization_revision: control!.authorization_revision,
      expected_appointment_revision: confirmed!.revision,
    }, {
      validate: data => readExtensionReceipt(data, visit.visit_id, confirmed!.id, deadline, {
        claimRevision: control!.claim_revision,
        authorizationRevision: control!.authorization_revision,
        sourceDecisionRevision: control!.source_decision_revision,
        visitRevision: visit.visit_revision,
        followupRevision: control!.followup_revision,
        appointmentRevision: confirmed!.revision,
      }),
      // The source Visit read carries no claim authorization token for a
      // claim targeting the confirmed Appointment; verify the settled
      // extension and unchanged frozen terms on that Appointment instead.
      verifyReadback: async (receipt, signal, request) => {
        const { data } = await request<ApiEnvelope<unknown>>(
          `/api/appointments/${confirmed!.id}`, { signal });
        return extensionReadbackMatches(
          readAppointmentContext(data, confirmed!.id), receipt,
          control!.approved_deadline);
      },
      onConfirmed: () => {
        setNotice({ role: "status", key: "extensionSaved" });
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
  }

  return <section className={styles.panel} aria-labelledby={`${formId}-title`}>
    <h2 id={`${formId}-title`} tabIndex={-1}>{t("extensionTitle")}</h2>
    <p className={styles.muted}>{t("extensionIntro")}</p>
    <dl className={styles.details}>
      <div><dt>{t("confirmedAppointment")}</dt>
        <dd className={styles.numeric}>
          {formatCairoDate(confirmed.service_date, locale)} · {t("bookingNumber")} {confirmed.number}
        </dd></div>
      {control.approved_deadline && <div><dt>{t("approvedDeadline")}</dt>
        <dd className={styles.numeric}>{formatCairoDate(control.approved_deadline, locale)}</dd></div>}
      {control.current_extension && <div><dt>{t("currentExtension")}</dt>
        <dd className={styles.numeric}>
          {formatCairoDate(control.current_extension.extended_deadline, locale)}</dd></div>}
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
    {command.unknown && <div>
      <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
      <button type="button" className="button-secondary" disabled={command.pending}
        onClick={() => command.reconcile(command.unknown!)}>{t("checkOriginal")}</button>
    </div>}
  </section>;
}
