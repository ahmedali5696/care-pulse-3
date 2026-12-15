"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, createCommand, type ApiEnvelope } from "../../lib/api";
import { formatEGP } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import type { ReadPatient } from "../patients/patient-model";
import { BookingForm } from "./booking-form";
import { discountReady, noDiscount, validateQuote, validateUrgentQuote, verifyFrozenSnapshot,
  type AppointmentDetail, type BookingReceipt, type Discount, type PriceQuote } from "./booking-model";
import { formatCalendarDay, type SlotSelection } from "./calendar";
import { useGuardedCommand } from "./guarded-command";
import { ServicePrice, ServiceSnapshot } from "./service-price";
import styles from "./appointments.module.css";

export type IntakeMode = "checkin" | "routine" | "emergency" | "urgent";

type Props = {
  mode: IntakeMode; patient: ReadPatient | null; selection: SlotSelection | null;
  date: string; generation: number; refreshScope: AbortSignal;
  onRefreshFacts: (scope: AbortSignal) => void; onNextIntake: () => void;
};
type Notice = "unknown" | "conflict" | "invalid" | "unavailable" | "denied" | "throttled";
type BookedCandidate = {
  id: string; number: number; service_type: string; classification: string; lane: string;
  starts_at: string | null; ends_at: string | null;
};
type CheckinReceipt = {
  appointment_id: string; patient_id: string; service_date: string; status: string;
  booking_number: number; position: number; appointment_revision: number;
};
type PricedBody = {
  patient_id: string; discount: Discount; expected_base_egp: string; expected_net_egp: string;
  expected_price_revision: number; physical_presence_confirmed: true;
  expected_schedule_revision?: number; expected_capacity_revision?: number;
  starts_at?: string; ends_at?: string;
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

export function IntakeForm(props: Props) {
  if (props.mode === "routine") {
    return <BookingForm patient={props.patient} selection={props.selection}
      onRefresh={props.onRefreshFacts} onNextBooking={props.onNextIntake}
      endpoint="/api/intake/routine" requirePresence
      expectedStatus="Waiting" expectedClassification="ROUTINE" expectedLane="MAIN" />;
  }
  return props.mode === "checkin" ? <CheckinIntake {...props} /> : <PricedIntake {...props} />;
}

function CheckinIntake({ patient, date, generation, refreshScope, onRefreshFacts, onNextIntake }: Props) {
  const t = useTranslations("intake");
  const history = useTranslations("patientHistory");
  const locale = useLocale();
  const serviceLabel = (code: string) =>
    history.has("values." + code) ? history("values." + code) : history("unknownValue");
  const { signal, request, recovery } = useProtectedSession();
  const uid = useId();
  const [candidates, setCandidates] = useState<BookedCandidate[] | null>(null);
  const [listError, setListError] = useState(false);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<AppointmentDetail | null>(null);
  const [queueRevision, setQueueRevision] = useState<number | null>(null);
  const [factsError, setFactsError] = useState(false);
  const [presence, setPresence] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmed, setConfirmed] = useState<CheckinReceipt | null>(null);
  const summary = useRef<HTMLParagraphElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const command = useGuardedCommand<CheckinReceipt>();
  const locked = command.pending || !!command.unknown || recovery.locked;
  const canSubmit = !!patient && !patient.archived && !!detail && detail.status === "Booked" &&
    queueRevision !== null && presence && !locked;

  useEffect(() => { if (notice || command.unknown) summary.current?.focus(); }, [notice, command.unknown]);
  useEffect(() => { if (confirmed) heading.current?.focus(); }, [confirmed]);
  useEffect(() => {
    setCandidates(null); setListError(false); setSelectedId(""); setDetail(null);
    setQueueRevision(null); setFactsError(false); setPresence(false); setNotice(null);
    if (!patient || !date || refreshScope.aborted || signal.aborted) return;
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([controller.signal, signal, refreshScope, AbortSignal.timeout(15_000)]);
    void (async () => {
      try {
        const query = new URLSearchParams({ patient_id: patient.id, status: "Booked", service_date: date, limit: "25" });
        const { data: page } = await request<ApiEnvelope<{ items: BookedCandidate[] }>>("/api/appointments?" + query, { signal: requestSignal });
        requestSignal.throwIfAborted();
        if (!Array.isArray(page.items)) throw new ApiError(503, "UNAVAILABLE");
        setCandidates(page.items.filter(item => item && typeof item.id === "string"));
      } catch (error) {
        if (!controller.signal.aborted && !signal.aborted && !refreshScope.aborted) setListError(true);
      }
    })();
    return () => controller.abort();
  }, [patient?.id, date, generation, refreshScope, signal, request]);

  useEffect(() => {
    setDetail(null); setQueueRevision(null); setFactsError(false); setPresence(false);
    if (!selectedId || signal.aborted) return;
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    void (async () => {
      try {
        const { data } = await request<ApiEnvelope<AppointmentDetail>>("/api/appointments/" + selectedId, { signal: requestSignal });
        requestSignal.throwIfAborted();
        if (data.id !== selectedId || data.status !== "Booked") throw new ApiError(503, "UNAVAILABLE");
        setDetail(data);
        const queue = new URLSearchParams({ date: data.service_date, lane: data.lane, limit: "1" });
        const { data: queueFacts } = await request<ApiEnvelope<{ queue_day_id: string | null; queue_day_revision: number }>>(
          "/api/queue?" + queue, { signal: requestSignal });
        requestSignal.throwIfAborted();
        if (!Number.isSafeInteger(queueFacts.queue_day_revision) ||
            queueFacts.queue_day_revision < (queueFacts.queue_day_id ? 1 : 0)) throw new ApiError(503, "UNAVAILABLE");
        setQueueRevision(queueFacts.queue_day_id ? queueFacts.queue_day_revision : 0);
      } catch {
        if (!controller.signal.aborted && !signal.aborted) { setFactsError(true); setDetail(null); }
      }
    })();
    return () => controller.abort();
  }, [selectedId, signal, request]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit || !patient || !detail || queueRevision === null) return;
    const body: Record<string, unknown> = {
      physical_presence_confirmed: true,
      expected_appointment_revision: detail.revision,
    };
    if (queueRevision > 0) body.expected_queue_day_revision = queueRevision;
    const path = "/api/appointments/" + detail.id + "/check-in";
    command.send({ ...createCommand(path, body), method: "POST" }, {
      validate: data => {
        if (!data || data.appointment_id !== detail.id || data.patient_id !== patient.id ||
            data.status !== "Waiting" || data.appointment_revision !== detail.revision + 1) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return data;
      },
      verify: async (receipt, verifySignal, read) => {
        const { data: current } = await read<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + receipt.appointment_id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        if (current.id !== receipt.appointment_id || current.status !== "Waiting" ||
            current.revision !== receipt.appointment_revision) throw new ApiError(503, "UNAVAILABLE");
        return { kind: "appointment", detail: current };
      },
      reconcile: async (reconcileSignal, read) => {
        await read<ApiEnvelope<AppointmentDetail>>("/api/appointments/" + detail.id, { signal: reconcileSignal });
      },
      onConfirmed: receipt => { setConfirmed(receipt); onRefreshFacts(signal); },
      onConflict: () => { setDetail(null); setQueueRevision(null); setPresence(false); onRefreshFacts(signal); },
      onDefinitiveError: error => setNotice(errorNotice(error)),
    });
    setNotice(null);
  }

  if (confirmed) return <section className={styles.section} aria-label={t("waitingConfirmed")}>
    <h3 ref={heading} tabIndex={-1} className={styles.status}>{t("waitingConfirmed")}</h3>
    <dl className={styles.details}>
      <div><dt>{history("number")}</dt><dd className={styles.numeric}>{confirmed.booking_number}</dd></div>
      <div><dt>{t("position")}</dt><dd className={styles.numeric}>{confirmed.position}</dd></div>
      <div><dt>{history("date")}</dt><dd>{formatCalendarDay(confirmed.service_date, locale)}</dd></div>
    </dl>
    <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
      if (!recovery.isLocked()) onNextIntake();
    }}>{t("nextIntake")}</button>
  </section>;

  return <form className={styles.section} onSubmit={submit} aria-busy={command.pending} aria-labelledby={uid + "-checkin"}>
    <h3 id={uid + "-checkin"}>{t("checkin")}</h3>
    <p className={styles.muted}>{t("checkinDescription")}</p>
    {(command.unknown || notice) && <p ref={summary} tabIndex={-1} className={styles.error}>{t(command.unknown ? "unknown" : notice!)}</p>}
    {!patient || patient.archived ? <p className={styles.muted}>{t(patient?.archived ? "archived" : "selectPatient")}</p> : <>
      {candidates === null && !listError && <p role="status" className={styles.muted}>{t("appointmentLoading")}</p>}
      {listError && <p role="alert" className={styles.error}>{t("unavailable")}</p>}
      {candidates && !candidates.length && <p className={styles.muted}>{t("noBooked")}</p>}
      {candidates && candidates.length > 0 && <fieldset className={styles.slotList}>
        <legend>{t("selectAppointment")}</legend>
        {candidates.map(candidate => <label className={styles.slot} key={candidate.id}>
          <input type="radio" name={uid + "-booked"} disabled={locked}
            checked={selectedId === candidate.id} onChange={() => setSelectedId(candidate.id)} />
          <span>{serviceLabel(candidate.service_type)} · #{candidate.number}</span>
        </label>)}
      </fieldset>}
      {factsError && <p role="alert" className={styles.error}>{t("unavailable")}</p>}
      <label><input type="checkbox" checked={presence} disabled={locked || !detail}
        onChange={event => setPresence(event.target.checked)} /> {t("presence")}</label>
      {!presence && detail && <p className={styles.muted}>{t("presenceRequired")}</p>}
      <div className={styles.actions}>
        <button type="submit" className="button-primary" disabled={!canSubmit}>{t(command.pending ? "pending" : "confirmIntake")}</button>
        {command.unknown && <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("reconcile")}</button>}
      </div>
    </>}
  </form>;
}

function PricedIntake({ mode, patient, selection, onRefreshFacts, onNextIntake }: Props) {
  const t = useTranslations("intake");
  const booking = useTranslations("booking");
  const locale = useLocale();
  const { session, signal, request, recovery } = useProtectedSession();
  const uid = useId();
  const urgent = mode === "urgent";
  const [discount, setDiscount] = useState<Discount>(noDiscount);
  const [quoted, setQuoted] = useState<{ key: string; quote: PriceQuote } | null>(null);
  const [quoteBusy, setQuoteBusy] = useState(false);
  const [presence, setPresence] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmed, setConfirmed] = useState<BookingReceipt | null>(null);
  const quoteRequest = useRef<AbortController | null>(null);
  const summary = useRef<HTMLParagraphElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const command = useGuardedCommand<BookingReceipt>();
  const quoteKey = JSON.stringify({ discount, mode, patient: patient?.id, selection });
  const latestQuoteKey = useRef(quoteKey);
  latestQuoteKey.current = quoteKey;
  const quote = quoted?.key === quoteKey ? quoted.quote : null;
  const locked = command.pending || !!command.unknown || recovery.locked;
  const doctorBlocked = urgent && session.role === "DOCTOR_OWNER";
  const canQuote = !!patient && !patient.archived && discountReady(discount) && !doctorBlocked &&
    (!urgent || !!selection);
  const canSubmit = !!patient && !patient.archived && !!quote && presence && !doctorBlocked && !locked &&
    (!urgent || !!selection);

  useEffect(() => { if (notice || command.unknown) summary.current?.focus(); }, [notice, command.unknown]);
  useEffect(() => { if (confirmed) heading.current?.focus(); }, [confirmed]);
  useEffect(() => () => quoteRequest.current?.abort(), []);
  useEffect(() => { setPresence(false); }, [quoteKey]);

  function editDiscount(next: Discount) {
    if (recovery.isLocked()) return;
    setDiscount(next); setQuoted(null); setNotice(null);
  }

  async function requestQuote() {
    if (!canQuote || quoteRequest.current || quoteBusy || recovery.isLocked() || signal.aborted) return;
    const controller = new AbortController();
    quoteRequest.current = controller; setQuoteBusy(true); setQuoted(null); setNotice(null); setPresence(false);
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    try {
      const query = new URLSearchParams({ service_type: "NEW_EXAMINATION",
        discount_type: discount.discount_type, discount_value: discount.discount_value });
      if (urgent) query.set("classification", "URGENT");
      const { data: pricing } = await request<ApiEnvelope<{ price_quote: PriceQuote }>>(
        "/api/settings/pricing?" + query, { signal: requestSignal });
      requestSignal.throwIfAborted();
      if (latestQuoteKey.current !== quoteKey || recovery.isLocked()) return;
      const currentQuote = urgent
        ? validateUrgentQuote(pricing.price_quote, discount)
        : validateQuote(pricing.price_quote, "NEW_EXAMINATION", discount);
      setQuoted({ key: quoteKey, quote: currentQuote });
    } catch (error) {
      if (!controller.signal.aborted && !signal.aborted && !recovery.isLocked() && latestQuoteKey.current === quoteKey) {
        if (error instanceof ApiError && error.status === 409) onRefreshFacts(signal);
        setNotice(errorNotice(error));
      }
    } finally {
      if (quoteRequest.current === controller) {
        quoteRequest.current = null;
        if (!controller.signal.aborted && !signal.aborted) setQuoteBusy(false);
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit || !patient || !quote) return;
    const trimmed: Discount = { ...discount, discount_reason: discount.discount_reason?.trim() ?? null };
    const body: PricedBody = {
      patient_id: patient.id, discount: trimmed,
      expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp,
      expected_price_revision: quote.price_revision, physical_presence_confirmed: true,
    };
    if (urgent && selection) {
      body.expected_schedule_revision = selection.scheduleRevision;
      if (selection.capacityRevision !== undefined) body.expected_capacity_revision = selection.capacityRevision;
      if (selection.startsAt && selection.endsAt) { body.starts_at = selection.startsAt; body.ends_at = selection.endsAt; }
    }
    command.send({ ...createCommand(urgent ? "/api/intake/urgent" : "/api/intake/emergency", body), method: "POST" }, {
      validate: receipt => {
        if (!receipt || receipt.patient_id !== patient.id || receipt.status !== "Waiting" ||
            receipt.service_type !== "NEW_EXAMINATION" ||
            receipt.classification !== (urgent ? "URGENT" : "EMERGENCY") ||
            receipt.lane !== (urgent ? "MAIN" : "EMERGENCY") ||
            receipt.base_egp !== body.expected_base_egp || receipt.net_egp !== body.expected_net_egp ||
            receipt.discount_type !== trimmed.discount_type ||
            receipt.discount_reason !== trimmed.discount_reason ||
            receipt.is_free !== (receipt.net_egp === "0.00") ||
            (urgent && receipt.is_free)) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return receipt;
      },
      verify: async (receipt, verifySignal, read) => {
        const { data: current } = await read<ApiEnvelope<BookingReceipt>>(
          "/api/appointments/" + receipt.id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        verifyFrozenSnapshot(current, receipt);
        return { kind: "booking", receipt };
      },
      reconcile: async (reconcileSignal, read) => {
        const query = new URLSearchParams({ patient_id: patient.id, limit: "25" });
        await read<ApiEnvelope<{ items: BookingReceipt[] }>>("/api/appointments?" + query, { signal: reconcileSignal });
      },
      onConfirmed: receipt => { setConfirmed(receipt); onRefreshFacts(signal); },
      onConflict: () => { setQuoted(null); setPresence(false); onRefreshFacts(signal); },
      onDefinitiveError: error => setNotice(errorNotice(error)),
    });
    setNotice(null);
  }

  if (confirmed) return <section className={styles.section} aria-label={t("waitingConfirmed")}>
    <h3 ref={heading} tabIndex={-1} className={styles.status}>{t("waitingConfirmed")}</h3>
    <p role="status">{t("confirmed", { name: patient?.name_parts.join(" ") ?? confirmed.patient_id,
      date: formatCalendarDay(confirmed.service_date, locale), net: formatEGP(confirmed.net_egp, locale) })}</p>
    <ServiceSnapshot receipt={confirmed} />
    <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
      if (recovery.isLocked()) return;
      setConfirmed(null); setDiscount(noDiscount); setQuoted(null); setPresence(false); onNextIntake();
    }}>{t("nextIntake")}</button>
  </section>;

  return <form className={styles.section} onSubmit={submit} aria-busy={command.pending} aria-labelledby={uid + "-priced"}>
    <h3 id={uid + "-priced"}>{t(urgent ? "urgent" : "emergency")}</h3>
    <p className={styles.muted}>{t(urgent ? "urgentDescription" : "emergencyDescription")}</p>
    {(command.unknown || notice) && <p ref={summary} tabIndex={-1} className={styles.error}>{t(command.unknown ? "unknown" : notice!)}</p>}
    {!patient || patient.archived ? <p className={styles.muted}>{t(patient?.archived ? "archived" : "selectPatient")}</p> : <>
      {doctorBlocked && <p role="alert" className={styles.error}>{t("doctorUrgent")}</p>}
      <ServicePrice discount={discount} onDiscount={editDiscount} quote={quote}
        disabled={locked || doctorBlocked} canQuote={canQuote && !locked && !quoteBusy} quoteBusy={quoteBusy}
        quotePrerequisite={doctorBlocked ? t("doctorUrgent") : !discountReady(discount) ? booking("quoteNeedsDiscount") : null}
        onQuote={() => void requestQuote()} />
      <label><input type="checkbox" checked={presence} disabled={locked || quoteBusy || !quote}
        onChange={event => setPresence(event.target.checked)} /> {t("presence")}</label>
      {!presence && quote && <p className={styles.muted}>{t("presenceRequired")}</p>}
      <div className={styles.actions}>
        <button type="submit" className="button-primary" disabled={!canSubmit || quoteBusy}>
          {t(command.pending ? "pending" : "confirmIntake")}</button>
        {command.unknown && <button type="button" className="button-secondary" disabled={command.pending}
          onClick={() => command.reconcile(command.unknown!)}>{t("reconcile")}</button>}
      </div>
    </>}
  </form>;
}
