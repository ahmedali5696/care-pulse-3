"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { cairoToday } from "../appointments/calendar";
import { useGuardedCommand } from "../appointments/guarded-command";
import { useProtectedSession } from "../clinic-shell";
import {
  fetchLane, fetchVisit, queueCommand, readAdmit, readUsableConfirmation,
  type AdmitProjection, type QueueEntry, type QueueLane, type UsableConfirmation,
} from "./queue-model";
import styles from "./queue.module.css";
import { RetryUnknown } from "./lanes";

export function AdmissionPanel({ lane, entry, head, stale, onClose, onAdmitted, onConflict }: {
  lane: QueueLane; entry: QueueEntry; head: QueueEntry | null; stale: boolean;
  onClose: () => void; onAdmitted: (receipt: AdmitProjection) => void;
  onConflict: () => void;
}) {
  const t = useTranslations("queue");
  const { request, signal, recovery } = useProtectedSession();
  const guarded = useGuardedCommand<AdmitProjection>();
  const [reason, setReason] = useState("");
  const [presence, setPresence] = useState(false);
  const [confirmation, setConfirmation] = useState<UsableConfirmation | null>(null);
  const [confirmationPhase, setConfirmationPhase] = useState<"idle" | "loading" | "ready" | "missing">("idle");
  const [error, setError] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  const oldDay = entry.service_date < cairoToday();
  const nonHead = head?.appointment_id !== entry.appointment_id;
  // B-14 requires a Doctor approval for every additional case while one is In Examination.
  const extra = lane.active_in_examination_count > 0;

  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    if (stale || !extra) { setConfirmationPhase("idle"); return; }
    const controller = new AbortController();
    const scope = AbortSignal.any([signal, controller.signal]);
    setConfirmationPhase("loading");
    const query = new URLSearchParams({
      appointment_id: entry.appointment_id, date: lane.service_date, lane: lane.lane,
    });
    (async () => {
      try {
        const { data } = await request<ApiEnvelope<unknown>>(
          `/api/queue/admission-confirmations/usable?${query}`, { signal: scope });
        scope.throwIfAborted();
        setConfirmation(readUsableConfirmation(data));
        setConfirmationPhase("ready");
      } catch {
        if (!scope.aborted) { setConfirmation(null); setConfirmationPhase("missing"); }
      }
    })();
    return () => controller.abort();
  }, [extra, stale, entry.appointment_id, entry.appointment_revision, lane.service_date, lane.lane,
    lane.queue_day_revision, lane.control_revision, lane.capacity_policy_version,
    lane.admission_policy_version, request, signal]);

  // The approval is only usable while it still binds this exact target and control state.
  const boundConfirmation = confirmation &&
    confirmation.appointment_revision === entry.appointment_revision &&
    confirmation.queue_day_revision === lane.queue_day_revision &&
    confirmation.control_revision === lane.control_revision &&
    confirmation.capacity_revision === lane.capacity_policy_version &&
    confirmation.admission_revision === lane.admission_policy_version ? confirmation : null;

  function submit() {
    if (!head || stale || recovery.isLocked() || guarded.pending) return;
    const body = {
      appointment_id: entry.appointment_id,
      patient_id: entry.patient_id,
      date: lane.service_date,
      lane: lane.lane,
      expected_appointment_revision: entry.appointment_revision,
      expected_queue_day_revision: lane.queue_day_revision,
      expected_control_revision: lane.control_revision,
      // D-04 guard keeps policy head version equal to its revision.
      expected_capacity_revision: lane.capacity_policy_version,
      expected_admission_revision: lane.admission_policy_version,
      expected_queue_entry_revision: entry.queue_entry_revision,
      expected_head_appointment_id: head.appointment_id,
      ...(nonHead ? { non_head_reason: reason.trim() } : {}),
      ...(extra && boundConfirmation ? { confirmation_id: boundConfirmation.id } : {}),
      ...(oldDay ? { physical_presence_confirmed: true } : {}),
    };
    const command = queueCommand("/api/queue/admit", body);
    void guarded.send(command, {
      validate: readAdmit,
      verify: async (receipt, scope, protectedRequest) => {
        const [fresh, visit] = await Promise.all([
          fetchLane(protectedRequest, lane.service_date, lane.lane, 0, scope),
          fetchVisit(protectedRequest, receipt.visit_id, scope),
        ]);
        if (fresh.queue_day_revision < receipt.queue_day_revision) throw new ApiError(409, "STALE_REVISION");
        if (visit.visit_id !== receipt.visit_id || visit.appointment_id !== receipt.appointment_id ||
            visit.patient_id !== receipt.patient_id) throw new ApiError(409, "STALE_REVISION");
        return { kind: "queue", date: lane.service_date, lane: lane.lane, queueDayRevision: fresh.queue_day_revision, visitId: visit.visit_id };
      },
      reconcile: async (scope, protectedRequest) => {
        await fetchLane(protectedRequest, lane.service_date, lane.lane, 0, scope);
      },
      onConfirmed: receipt => onAdmitted(receipt),
      onConflict: () => { setError(false); onConflict(); },
      onDefinitiveError: () => setError(true),
    });
  }

  const blocked = oldDay && !presence || nonHead && !reason.trim() || extra && !boundConfirmation;
  return <section className={styles.panel} aria-labelledby="admission-title">
    <div className={styles.panelHeading}>
      <h2 id="admission-title" ref={heading} tabIndex={-1}>{t("admitTitle")}</h2>
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={onClose}>{t("close")}</button>
    </div>
    <dl className={styles.controls}>
      <div className={styles.control}><dt>{t("patient")}</dt><dd dir="auto">{entry.patient_name}</dd></div>
      <div className={styles.control}><dt>{t("lane")}</dt><dd>{t(lane.lane === "MAIN" ? "mainLane" : "emergencyLane")}</dd></div>
      <div className={styles.control}><dt>{t("date")}</dt><dd className={styles.numeric}>{lane.service_date}</dd></div>
      <div className={styles.control}><dt>{t("position")}</dt><dd className={styles.numeric}>{entry.position}</dd></div>
      <div className={styles.control}><dt>{t("bookingNumber")}</dt><dd className={styles.numeric}>{entry.booking_number}</dd></div>
      <div className={styles.control}><dt>{t("appointmentRevision")}</dt><dd className={styles.numeric}>{entry.appointment_revision}</dd></div>
    </dl>
    {nonHead && <label className={styles.field}><span>{t("nonHeadReason")}</span>
      <textarea required maxLength={512} value={reason} disabled={recovery.locked}
        onChange={event => { if (!recovery.isLocked()) setReason(event.target.value); }} />
    </label>}
    {oldDay && <label className={styles.field}><span>{t("oldDayPresence")}</span>
      <span><input type="checkbox" checked={presence} disabled={recovery.locked}
        onChange={event => { if (!recovery.isLocked()) setPresence(event.target.checked); }} /> {t("oldDayPresenceConfirm")}</span>
    </label>}
    {extra && <div className={styles.section}>
      <h3>{t("extraCase")}</h3>
      {confirmationPhase === "loading" && <p role="status">{t("loading")}</p>}
      {confirmationPhase !== "loading" && !boundConfirmation && <p className={styles.error}>{t("extraCaseRequired")}</p>}
      {boundConfirmation && <p className={styles.status}>{t("usableApproval")} <bdi dir="ltr" className={styles.numeric}>{boundConfirmation.id}</bdi> · {t("approvalExpires")} <bdi dir="ltr">{boundConfirmation.expires_at}</bdi></p>}
    </div>}
    {error && <p role="alert" className={styles.error}>{t("admitError")}</p>}
    {guarded.unknown && <RetryUnknown
      onRetry={() => guarded.unknown && guarded.reconcile(guarded.unknown)} />}
    <div className={styles.actions}>
      <button type="button" className="button-primary"
        disabled={recovery.locked || guarded.pending || blocked || stale}
        onClick={submit}>{guarded.pending ? t("admitting") : t("admitSubmit")}</button>
    </div>
  </section>;
}
