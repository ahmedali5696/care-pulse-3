"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, createCommand, type ApiEnvelope } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import { SlotPicker, cairoToday, formatCalendarDay, type SlotSelection } from "./calendar";
import { hasRescheduleEvidence, validateFollowupControl,
  type AppointmentDetail, type CancellationControl } from "./booking-model";
import { useGuardedCommand } from "./guarded-command";
import { UrgentReplacement } from "./urgent-replacement";
import styles from "./appointments.module.css";

type Props = {
  appointmentId: string | null;
  onClose: () => void;
  onRefreshFacts: (scope: AbortSignal) => void;
};
type Notice = "unknown" | "conflict" | "invalid" | "unavailable" | "denied" | "throttled";
type CancelReceipt = {
  appointment_id: string; status: string; appointment_revision: number;
  replacement_appointment_id: string | null;
};
type RescheduleReceipt = {
  appointment_id: string; status: string; appointment_revision: number;
  service_date: string; number: number;
};
type ConfirmedChange = {
  kind: "cancelled" | "moved";
  status: string; service_date: string; number: number;
} | {
  kind: "replaced";
  status: string; service_date: string; number: number;
  replacementId: string; replacementNumber: number;
};

function errorNotice(error: unknown): Notice {
  if (error instanceof ApiError) {
    if (error.status === 422) return "invalid";
    if ([401, 403, 404].includes(error.status)) return "denied";
    if (error.status === 409) return "conflict";
    if (error.status === 429) return "throttled";
  }
  return "unavailable";
}

export function IndividualChange({ appointmentId, onClose, onRefreshFacts }: Props) {
  const t = useTranslations("individualChange");
  const intake = useTranslations("intake");
  const history = useTranslations("patientHistory");
  const locale = useLocale();
  const { session, signal, request, recovery } = useProtectedSession();
  const uid = useId();
  const [detail, setDetail] = useState<AppointmentDetail | null>(null);
  const [control, setControl] = useState<CancellationControl | null>(null);
  const [queueRevision, setQueueRevision] = useState<number | null>(null);
  const [factsError, setFactsError] = useState<Notice | null>(null);
  const [rejection, setRejection] = useState<Notice | null>(null);
  const [factsKey, setFactsKey] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [destinationDate, setDestinationDate] = useState<string | null>(null);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [priceRevision, setPriceRevision] = useState<number | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [moveReason, setMoveReason] = useState("");
  const [presence, setPresence] = useState(false);
  const [done, setDone] = useState<ConfirmedChange | null>(null);
  const cancelCommand = useGuardedCommand<CancelReceipt>();
  const moveCommand = useGuardedCommand<RescheduleReceipt>();
  const summary = useRef<HTMLParagraphElement | null>(null);
  const doneHeading = useRef<HTMLHeadingElement>(null);
  const appointmentScope = useRef<string | null>(null);
  const locked = recovery.locked || cancelCommand.pending || moveCommand.pending ||
    !!cancelCommand.unknown || !!moveCommand.unknown;
  // A facts refresh keeps the panel mounted for the date control, but every
  // mutation must wait for the authoritative evidence it would submit.
  const mutationLocked = locked || refreshing;
  const reasonReady = (value: string) =>
    !!value.trim() && ![...value].some(character => character.charCodeAt(0) < 32);
  const cancelReasonReady = reasonReady(cancelReason);
  const moveReasonReady = reasonReady(moveReason);

  useEffect(() => { if (factsError || rejection || cancelCommand.unknown || moveCommand.unknown) summary.current?.focus(); },
    [factsError, rejection, detail, cancelCommand.unknown, moveCommand.unknown]);
  useEffect(() => { if (done) doneHeading.current?.focus(); }, [done]);

  useEffect(() => {
    // A fresh evidence read for the same appointment preserves the chosen
    // destination; only crossing to another appointment resets it.
    const scopeChanged = appointmentScope.current !== appointmentId;
    appointmentScope.current = appointmentId;
    // Same-appointment refresh keeps the last detail rendered so the date
    // control is not unmounted mid-edit; fresh facts replace it below.
    if (scopeChanged) setDetail(null);
    setControl(null); setQueueRevision(null);
    setFactsError(null);
    if (scopeChanged) { setDestinationDate(null); setRejection(null); }
    setSelection(null); setPriceRevision(null);
    setPresence(false); setDone(null); setCancelReason(""); setMoveReason("");
    setRefreshing(true);
    if (!appointmentId || signal.aborted) { setRefreshing(false); return; }
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    void (async () => {
      try {
        const { data } = await request<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + appointmentId, { signal: requestSignal });
        requestSignal.throwIfAborted();
        if (data.id !== appointmentId || !Number.isSafeInteger(data.revision) || data.revision < 0) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        let parsed: CancellationControl | null = null;
        if (data.followup_control) {
          try { parsed = validateFollowupControl(data.followup_control); }
          catch (error) { if (!(error instanceof ApiError)) throw error; }
        }
        setDetail(data); setControl(parsed);
        setDestinationDate(current => current ?? data.service_date);
        setSelection(null); setPresence(false);
        if (data.status === "Waiting") {
          const queue = new URLSearchParams({ date: data.service_date, lane: data.lane, limit: "1" });
          const { data: queueFacts } = await request<ApiEnvelope<{
            queue_day_revision: number; queue_day_id: string | null; service_date: string; lane: string;
          }>>(
            "/api/queue?" + queue, { signal: requestSignal });
          requestSignal.throwIfAborted();
          if (typeof queueFacts.queue_day_id !== "string" || !queueFacts.queue_day_id ||
              queueFacts.service_date !== data.service_date || queueFacts.lane !== data.lane ||
              !Number.isSafeInteger(queueFacts.queue_day_revision) || queueFacts.queue_day_revision < 1) {
            throw new ApiError(503, "UNAVAILABLE");
          }
          setQueueRevision(queueFacts.queue_day_revision);
        } else {
          setQueueRevision(null);
        }
      } catch (error) {
        if (!controller.signal.aborted && !signal.aborted) { setDetail(null); setFactsError(errorNotice(error)); }
      } finally {
        if (!controller.signal.aborted && !signal.aborted) setRefreshing(false);
      }
    })();
    return () => controller.abort();
  }, [appointmentId, factsKey, signal, request]);

  useEffect(() => {
    if (!detail || detail.classification !== "URGENT" || signal.aborted) return;
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    void (async () => {
      try {
        const { data } = await request<ApiEnvelope<{ price_revision: number }>>(
          "/api/settings/pricing", { signal: requestSignal });
        requestSignal.throwIfAborted();
        if (!Number.isSafeInteger(data.price_revision) || data.price_revision < 0) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        setPriceRevision(data.price_revision);
      } catch {
        if (!controller.signal.aborted && !signal.aborted) setPriceRevision(null);
      }
    })();
    return () => controller.abort();
  }, [detail?.id, detail?.classification, factsKey, signal, request]);

  function reloadFacts() {
    if (recovery.isLocked()) return;
    setRefreshing(true); setQueueRevision(null); setFactsError(null);
    setFactsKey(previous => previous + 1);
  }

  function rejectChange(notice: Notice) {
    setRejection(notice);
    reloadFacts();
    onRefreshFacts(signal);
  }

  if (!appointmentId) return <section className={styles.panel} aria-labelledby={uid + "-change-title"}>
    <h2 id={uid + "-change-title"}>{t("title")}</h2>
    <p className={styles.muted}>{t("choosePrompt")}</p>
  </section>;

  if (detail?.id !== appointmentId && !factsError) return <section className={styles.panel} aria-labelledby={uid + "-change-title"}>
    <h2 id={uid + "-change-title"}>{t("title")}</h2>
    <p role="status" className={styles.muted}>{t("loading")}</p>
  </section>;

  if (!detail || detail.id !== appointmentId) return <section className={styles.panel} aria-labelledby={uid + "-change-title"}>
    <h2 id={uid + "-change-title"}>{t("title")}</h2>
    <p ref={summary} tabIndex={-1} role="alert" className={styles.error}>{t(factsError === "denied" ? "denied" : "unavailable")}</p>
    <div className={styles.actions}>
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={reloadFacts}>{t("refreshDetail")}</button>
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={onClose}>{t("closeChange")}</button>
    </div>
  </section>;

  const currentDetail = detail;
  const movable = currentDetail.lane === "MAIN" && (currentDetail.status === "Booked" || currentDetail.status === "Waiting") &&
    (currentDetail.classification === "ROUTINE" || currentDetail.classification === "URGENT");
  const cancellable = currentDetail.status === "Booked" || currentDetail.status === "Waiting";
  const isFollowup = currentDetail.service_type === "FOLLOW_UP";
  const moveControl = hasRescheduleEvidence(control) ? control : null;
  const queueReady = currentDetail.status !== "Waiting" || queueRevision !== null;
  const destination = destinationDate ?? currentDetail.service_date;
  const sameDay = destination === currentDetail.service_date;
  const routineWaitingSameDay = currentDetail.classification === "ROUTINE" && currentDetail.status === "Waiting" && sameDay;
  const urgentCrossDay = currentDetail.classification === "URGENT" && !sameDay;
  const urgentEligibleToday = currentDetail.classification !== "URGENT" ||
    (currentDetail.status === "Waiting" && sameDay && destination === cairoToday());
  const optedOut = moveControl?.decision_kind === "OPTED_OUT";
  const doctorDeadlineBlocks = !!moveControl && session.role === "RECEPTIONIST" &&
    moveControl.decision_actor_role === "DOCTOR_OWNER" && moveControl.decision_kind === "DEADLINE" &&
    !!moveControl.decision_deadline_date && destination > moveControl.decision_deadline_date;
  const beyondFrozen = !!moveControl?.approved_deadline && destination > moveControl.approved_deadline;
  const extensionReady = !beyondFrozen || (!!moveControl?.current_extension &&
    destination <= moveControl.current_extension.extended_deadline);
  const moveEligible = movable && !routineWaitingSameDay && !urgentCrossDay && urgentEligibleToday &&
    !!selection && selection.serviceDate === destination && moveReasonReady &&
    (!isFollowup || (!!moveControl && !optedOut && !doctorDeadlineBlocks && extensionReady)) &&
    (currentDetail.classification !== "URGENT" || (presence && priceRevision !== null)) && queueReady && !mutationLocked;
  const cancelEligible = cancellable && cancelReasonReady && !mutationLocked &&
    (!isFollowup || !!control) && queueReady;

  function submitCancel(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cancelEligible) return;
    const body: Record<string, unknown> = {
      reason: cancelReason.trim(), expected_appointment_revision: currentDetail.revision,
    };
    if (currentDetail.status === "Waiting" && queueRevision !== null) body.expected_queue_day_revision = queueRevision;
    if (isFollowup && control) {
      body.expected_claim_revision = control.claim_revision;
      body.expected_source_revision = control.source_decision_revision;
      body.expected_authorization_revision = control.authorization_revision;
    }
    cancelCommand.send({ ...createCommand("/api/appointments/" + currentDetail.id + "/cancel", body), method: "POST" }, {
      validate: receipt => {
        if (!receipt || receipt.appointment_id !== currentDetail.id || receipt.status !== "Cancelled" ||
            receipt.appointment_revision !== currentDetail.revision + 1 || receipt.replacement_appointment_id !== null) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return receipt;
      },
      verify: async (receipt, verifySignal, read) => {
        const { data: current } = await read<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + currentDetail.id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        if (current.id !== currentDetail.id || current.status !== "Cancelled" || current.revision !== receipt.appointment_revision ||
            current.service_date !== currentDetail.service_date || current.number !== currentDetail.number) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return { kind: "appointment", detail: current };
      },
      reconcile: async (reconcileSignal, read) => {
        await read<ApiEnvelope<AppointmentDetail>>("/api/appointments/" + currentDetail.id, { signal: reconcileSignal });
      },
      onConfirmed: receipt => {
        setDone({ kind: "cancelled", status: receipt.status, service_date: currentDetail.service_date, number: currentDetail.number });
        onRefreshFacts(signal);
      },
      onDefinitiveError: error => rejectChange(errorNotice(error)),
    });
  }

  function submitMove(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!moveEligible || !selection) return;
    const body: Record<string, unknown> = {
      service_date: destination, reason: moveReason.trim(),
      expected_appointment_revision: currentDetail.revision,
      expected_schedule_revision: selection.scheduleRevision,
    };
    if (selection.capacityRevision !== undefined) body.expected_capacity_revision = selection.capacityRevision;
    if (currentDetail.status === "Waiting" && queueRevision !== null) body.expected_queue_day_revision = queueRevision;
    if (currentDetail.classification === "URGENT") {
      body.expected_price_revision = priceRevision;
      body.physical_presence_confirmed = true;
    }
    if (isFollowup && moveControl) {
      body.expected_claim_revision = moveControl.claim_revision;
      body.expected_source_decision_revision = moveControl.source_decision_revision;
      body.expected_visit_revision = moveControl.visit_revision;
      body.expected_followup_revision = moveControl.followup_revision;
      body.expected_authorization_revision = moveControl.authorization_revision;
      if (beyondFrozen) body.extension_event_id = moveControl.current_extension!.event_id;
    }
    if (selection.startsAt && selection.endsAt) { body.starts_at = selection.startsAt; body.ends_at = selection.endsAt; }
    const expectedStatus = currentDetail.status === "Waiting" && sameDay ? "Waiting" : "Booked";
    moveCommand.send({ ...createCommand("/api/appointments/" + currentDetail.id + "/reschedule", body), method: "POST" }, {
      validate: receipt => {
        if (!receipt || receipt.appointment_id !== currentDetail.id ||
            receipt.status !== expectedStatus || !Number.isSafeInteger(receipt.number) || receipt.number < 1 ||
            (sameDay && receipt.number !== currentDetail.number) ||
            receipt.appointment_revision !== currentDetail.revision + 1 || receipt.service_date !== destination) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return receipt;
      },
      verify: async (receipt, verifySignal, read) => {
        const { data: current } = await read<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + currentDetail.id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        if (current.id !== currentDetail.id || current.service_date !== receipt.service_date || current.revision !== receipt.appointment_revision ||
            current.status !== receipt.status || current.number !== receipt.number) throw new ApiError(503, "UNAVAILABLE");
        return { kind: "appointment", detail: current };
      },
      reconcile: async (reconcileSignal, read) => {
        await read<ApiEnvelope<AppointmentDetail>>("/api/appointments/" + currentDetail.id, { signal: reconcileSignal });
      },
      onConfirmed: receipt => {
        setDone({ kind: "moved", status: receipt.status, service_date: receipt.service_date, number: receipt.number });
        onRefreshFacts(signal);
      },
      onDefinitiveError: error => rejectChange(errorNotice(error)),
    });
  }

  const notice = factsError ?? rejection;
  const moveNotice = cancelCommand.unknown || moveCommand.unknown ? t("unknown") :
    notice ? t(notice === "unavailable" ? "changeUnavailable" : notice === "denied" ? "changeDenied" : notice) : null;
  const displayedFacts = done ?? currentDetail;
  const displayedStatus = history.has("values." + displayedFacts.status) ? history("values." + displayedFacts.status) : history("unknownValue");

  return <section className={styles.panel} aria-labelledby={uid + "-change-title"}>
    <div className={styles.heading}>
      <h2 id={uid + "-change-title"}>{t("title")}</h2>
      {!done && <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
        if (!recovery.isLocked()) onClose();
      }}>{t("closeChange")}</button>}
    </div>
    {refreshing && <p role="status" className={styles.muted}>{t("loading")}</p>}
    <dl className={styles.details}>
      <div><dt>{history("number")}</dt><dd className={styles.numeric}>{displayedFacts.number}</dd></div>
      <div><dt>{history("appointmentId")}</dt><dd><bdi dir="ltr">{currentDetail.id}</bdi></dd></div>
      <div><dt>{history("status")}</dt><dd>{displayedStatus}</dd></div>
      <div><dt>{history("date")}</dt><dd><time dateTime={displayedFacts.service_date}>{formatCalendarDay(displayedFacts.service_date, locale)}</time></dd></div>
    </dl>
    {done ? <section className={styles.section}>
      <h3 ref={doneHeading} tabIndex={-1} className={styles.status}>
        {done.kind === "cancelled" ? t("cancelledConfirmed") :
          done.kind === "replaced" ?
            intake("replacementConfirmed", { id: done.replacementId, number: done.replacementNumber }) :
            t("rescheduledConfirmed", { date: formatCalendarDay(done.service_date, locale), status: displayedStatus, number: done.number })}
      </h3>
      {done.kind === "moved" && currentDetail.status === "Waiting" && currentDetail.service_date !== done.service_date &&
        <p>{t("newAttendanceRequired")}</p>}
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
        if (!recovery.isLocked()) onClose();
      }}>{t("closeChange")}</button>
    </section> : <>
      {moveNotice && <p ref={summary} tabIndex={-1} role="alert" className={styles.error}>{moveNotice}</p>}
      <div className={styles.actions}>
        <button type="button" className="button-secondary" disabled={mutationLocked} onClick={reloadFacts}>{t("refreshDetail")}</button>
      </div>
      {!cancellable && <p className={styles.muted}>{t("notEligible")}</p>}
      {cancellable && <form className={styles.section} onSubmit={submitCancel} aria-busy={cancelCommand.pending}>
        <h3>{t("cancelTitle")}</h3>
        <p className={styles.muted}>{t("cancelDescription")}</p>
        <label className={styles.field}><span>{t("reason")}</span>
          <input dir="auto" autoComplete="off" required disabled={locked} value={cancelReason}
            aria-invalid={!cancelReasonReady || undefined} aria-describedby={!cancelReasonReady ? uid + "-cancel-reason" : undefined}
            onChange={event => setCancelReason(event.target.value)} />
        </label>
        {!cancelReasonReady && <p id={uid + "-cancel-reason"} className={styles.error}>{t("reasonRequired")}</p>}
        {isFollowup && !control && <p className={styles.error}>{t("cancelEvidenceUnavailable")}</p>}
        {!queueReady && <p className={styles.muted}>{t("queueEvidenceUnavailable")}</p>}
        <div className={styles.actions}>
          <button type="submit" className="button-primary" disabled={!cancelEligible}>
            {t(cancelCommand.pending ? "pending" : "cancelSubmit")}</button>
          {cancelCommand.unknown && <button type="button" className="button-secondary" disabled={cancelCommand.pending}
            onClick={() => cancelCommand.reconcile(cancelCommand.unknown!)}>{t("reconcile")}</button>}
        </div>
      </form>}
      {movable && <form className={styles.section} onSubmit={submitMove} aria-busy={moveCommand.pending}>
        <h3>{t("rescheduleTitle")}</h3>
        <p className={styles.muted}>{t("rescheduleDescription")}</p>
        {routineWaitingSameDay && <p className={styles.error}>{t("sameDayRoutineDenied")}</p>}
        {urgentCrossDay && <p className={styles.error}>{t("crossDayUrgentDenied")}</p>}
        {isFollowup && moveControl?.approved_deadline &&
          <p>{t("followupDeadline", { date: formatCalendarDay(moveControl.approved_deadline, locale) })}</p>}
        {isFollowup && moveControl?.current_extension &&
          <p>{t("extensionDeadline", { date: formatCalendarDay(moveControl.current_extension.extended_deadline, locale) })}</p>}
        {isFollowup && !moveControl && <p className={styles.error}>{t("evidenceUnavailable")}</p>}
        {isFollowup && optedOut && <p className={styles.error}>{t("optedOut")}</p>}
        {isFollowup && doctorDeadlineBlocks && <p className={styles.error}>{t("doctorDeadline")}</p>}
        {isFollowup && beyondFrozen && !extensionReady && <p className={styles.error}>{t("evidenceUnavailable")}</p>}
        <label className={styles.field}><span>{t("destinationDate")}</span>
          <input type="date" dir="ltr" required disabled={locked} value={destination}
            onChange={event => {
              const value = event.currentTarget.value;
              if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || recovery.isLocked()) return;
              setDestinationDate(value); setSelection(null); setPriceRevision(null); setPresence(false);
              reloadFacts();
            }} />
        </label>
        <SlotPicker date={destination} generation={factsKey} refreshScope={signal}
          selection={selection} locked={locked}
          onSelect={next => { if (!recovery.isLocked()) { setSelection(next); setPresence(false); } }}
          onRefresh={reloadFacts} />
        <label className={styles.field}><span>{t("reason")}</span>
          <input dir="auto" autoComplete="off" required disabled={locked} value={moveReason}
            aria-invalid={!moveReasonReady || undefined} aria-describedby={!moveReasonReady ? uid + "-move-reason" : undefined}
            onChange={event => setMoveReason(event.target.value)} />
        </label>
        {!moveReasonReady && <p id={uid + "-move-reason"} className={styles.error}>{t("reasonRequired")}</p>}
        {currentDetail.classification === "URGENT" && <>
          <label><input type="checkbox" checked={presence} disabled={locked || !selection}
            onChange={event => setPresence(event.target.checked)} /> {t("presenceUrgent")}</label>
          {!presence && <p className={styles.muted}>{t("presenceRequired")}</p>}
        </>}
        <div className={styles.actions}>
          <button type="submit" className="button-primary" disabled={!moveEligible}>
            {t(moveCommand.pending ? "pending" : "rescheduleSubmit")}</button>
          {moveCommand.unknown && <button type="button" className="button-secondary" disabled={moveCommand.pending}
            onClick={() => moveCommand.reconcile(moveCommand.unknown!)}>{t("reconcile")}</button>}
        </div>
      </form>}
      {!movable && cancellable && <p className={styles.muted}>{t("notEligible")}</p>}
      {session.role === "RECEPTIONIST" && currentDetail.classification === "ROUTINE" && currentDetail.lane === "MAIN" &&
        (currentDetail.status === "Booked" || currentDetail.status === "Waiting") && !done && (
        <UrgentReplacement detail={detail} control={control} queueRevision={queueRevision}
          factsBusy={refreshing} onRefreshFacts={onRefreshFacts} onRejected={rejectChange}
          onReplaced={receipt => setDone({
            kind: "replaced", status: receipt.status, service_date: currentDetail.service_date,
            number: currentDetail.number, replacementId: receipt.replacement_appointment_id,
            replacementNumber: receipt.new_number,
          })} />
      )}
    </>}
  </section>;
}
