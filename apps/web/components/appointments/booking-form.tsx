"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, createCommand, isUnknownOutcome, type ApiEnvelope, type Command } from "../../lib/api";
import { formatEGP } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import type { ReadPatient } from "../patients/patient-model";
import { formatCalendarDay, formatSlotInterval, type SlotSelection } from "./calendar";
import { bookingBody, canRequestException, discountReady, noDiscount, quoteMatchesSource, quoteService,
  validateQuote, validateReceipt, verifyFrozenSnapshot, type BookingBody, type BookingIntent,
  type BookingReceipt, type Discount, type PriceQuote, type ServiceType, type SourceChoice } from "./booking-model";
import { FollowupSource } from "./followup-source";
import { ServicePrice, ServiceSnapshot } from "./service-price";
import styles from "./appointments.module.css";

type Props = {
  patient: ReadPatient | null; selection: SlotSelection | null;
  onRefresh: (scope: AbortSignal) => void;
  onNextBooking: () => void;
  endpoint?: string; requirePresence?: boolean;
  expectedStatus?: string; expectedClassification?: string; expectedLane?: string;
};
type ConfirmedBooking = { receipt: BookingReceipt; patientName: string };
type DraftProps = Omit<Props, "onNextBooking"> & { onConfirmed: (booking: ConfirmedBooking) => void };
type Notice = "unknown" | "conflict" | "invalid" | "unavailable" | "denied" | "staleQuote" | "throttled";
type Quoted = { key: string; quote: PriceQuote };
type BookingCommand = Command & { method: "POST" };
type UnknownBooking = { command: BookingCommand; receipt?: BookingReceipt };

function errorNotice(error: unknown): Notice {
  if (error instanceof ApiError) {
    if (error.status === 422) return "invalid";
    if ([401, 403, 404].includes(error.status)) return "denied";
    if (error.status === 409) return "conflict";
    if (error.status === 429) return "throttled";
  }
  return "unavailable";
}

function BookingReadback({ patient, selection, quote }: { patient: ReadPatient; selection: SlotSelection; quote: PriceQuote }) {
  const t = useTranslations("booking");
  const appointments = useTranslations("appointments");
  const history = useTranslations("patientHistory");
  const locale = useLocale();
  const uid = useId();
  return <section className={styles.section} aria-labelledby={uid + "-readback"}>
    <h3 id={uid + "-readback"}>{t("readback")}</h3>
    <dl className={styles.details}>
      <div className={styles.full}><dt>{appointments("selectedPatient")}</dt><dd><bdi>{patient.name_parts.join(" ")}</bdi></dd></div>
      <div className={styles.full}><dt>{appointments("patientId")}</dt><dd><bdi dir="ltr" className={styles.numeric}>{patient.id}</bdi></dd></div>
      <div><dt>{appointments("date")}</dt><dd><time dateTime={selection.serviceDate}>{formatCalendarDay(selection.serviceDate, locale)}</time></dd></div>
      <div><dt>{history("bookingMode")}</dt><dd>{selection.startsAt && selection.endsAt
        ? <bdi>{formatSlotInterval(selection.startsAt, selection.endsAt, locale)}</bdi> : appointments("openDay")}</dd></div>
      <div><dt>{t("service")}</dt><dd>{t(quote.service_type === "FOLLOW_UP" ? "followUp" : "newExamination")}</dd></div>
      <div className={styles.netValue}><dt>{t("net")}</dt><dd className={styles.numeric}><bdi>{formatEGP(quote.net_egp, locale)}</bdi></dd></div>
    </dl>
  </section>;
}

export function BookingForm({ onNextBooking, ...draft }: Props) {
  const [confirmed, setConfirmed] = useState<ConfirmedBooking | null>(null);
  return confirmed ? <ConfirmedSummary booking={confirmed} onNext={() => {
    setConfirmed(null);
    onNextBooking();
  }} /> : <BookingDraft key={draft.patient?.id ?? "none"} {...draft} onConfirmed={setConfirmed} />;
}

function ConfirmedSummary({ booking, onNext }: { booking: ConfirmedBooking; onNext: () => void }) {
  const t = useTranslations("booking");
  const appointments = useTranslations("appointments");
  const locale = useLocale();
  const { recovery } = useProtectedSession();
  const heading = useRef<HTMLHeadingElement>(null);
  const { receipt, patientName } = booking;
  useEffect(() => { heading.current?.focus(); }, []);
  return <section className={styles.section} aria-label={t("confirmedSummary")}>
    <h3 id="confirmed-booking-title" ref={heading} tabIndex={-1} className={styles.status}
      aria-describedby="confirmed-booking-description">{receipt.status === "Waiting" ? t("intakeWaiting") : t("booked")}</h3>
    <p id="confirmed-booking-description" hidden>{t("confirmedReadback", {
      name: patientName, id: receipt.patient_id, date: formatCalendarDay(receipt.service_date, locale),
      service: t(receipt.service_type === "FOLLOW_UP" ? "followUp" : "newExamination"),
      net: formatEGP(receipt.net_egp, locale),
    })}</p>
    <dl className={styles.details}>
      <div className={styles.full}><dt>{appointments("selectedPatient")}</dt><dd><bdi>{patientName}</bdi></dd></div>
      <div className={styles.full}><dt>{appointments("patientId")}</dt><dd><bdi dir="ltr" className={styles.numeric}>{receipt.patient_id}</bdi></dd></div>
    </dl>
    <ServiceSnapshot receipt={receipt} />
    <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
      if (!recovery.isLocked()) onNext();
    }}>{t("newBooking")}</button>
  </section>;
}

function BookingDraft({
  patient, selection, onRefresh, onConfirmed,
  endpoint = "/api/appointments", requirePresence = false,
  expectedStatus = "Booked", expectedClassification = "ROUTINE", expectedLane = "MAIN",
}: DraftProps) {
  const t = useTranslations("booking");
  const { session, signal, request, recovery } = useProtectedSession();
  const { begin, finish, detach, rememberReceipt, isLocked } = recovery;
  const uid = useId();
  const [service, setService] = useState<ServiceType>("NEW_EXAMINATION");
  const [selectedSource, setSelectedSource] = useState<SourceChoice | null>(null);
  const [choice, setChoice] = useState<"fallback" | "exception" | null>(null);
  const [fallbackAck, setFallbackAck] = useState(false);
  const [exceptionReason, setExceptionReason] = useState("");
  const [discount, setDiscount] = useState<Discount>(noDiscount);
  const [presence, setPresence] = useState(false);
  const [quoted, setQuoted] = useState<Quoted | null>(null);
  const [sourceGeneration, setSourceGeneration] = useState(0);
  const [quoteBusy, setQuoteBusy] = useState(false);
  const [pending, setPending] = useState(false);
  const [unknownBooking, setUnknownBooking] = useState<UnknownBooking | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const quoteRequest = useRef<AbortController | null>(null);
  const bookingRequest = useRef<AbortController | null>(null);
  const activeCommand = useRef<BookingCommand | null>(null);
  const reasonScope = useRef("");
  const summary = useRef<HTMLParagraphElement | null>(null);
  const date = selection?.serviceDate;
  const source = service === "FOLLOW_UP" && selectedSource?.qualification.intended_service_date === date ? selectedSource : null;
  const exceptionAvailable = !!source && canRequestException(source.qualification, session.role);
  const intent: BookingIntent | null = service === "NEW_EXAMINATION" ? "new" : !source ? null :
    source.qualification.preferential_available ? "preferential" :
      choice === "fallback" ? "fallback" : choice === "exception" && exceptionAvailable ? "exception" : null;
  const quoteKey = JSON.stringify({ selection, service, intent, source, discount });
  const latestQuoteKey = useRef(quoteKey);
  latestQuoteKey.current = quoteKey;
  const quote = quoted?.key === quoteKey ? quoted.quote : null;
  const locked = pending || !!unknownBooking || recovery.locked;
  const quotePrerequisite = !intent ? source ? "quoteNeedsChoice" : "quoteNeedsSource" :
    source && !source.qualification.price_quote ? "sourceUnavailable" :
      !discountReady(discount) ? "quoteNeedsDiscount" : null;
  const canQuote = !!patient && !patient.archived && !!selection && !quotePrerequisite;
  const exceptionReady = intent !== "exception" || (
    (session.role !== "DOCTOR_OWNER" || !!exceptionReason.trim()) &&
    ![...exceptionReason].some(character => character.charCodeAt(0) < 32)
  );
  const canSubmit = canQuote && !!quote && exceptionReady && (intent !== "fallback" || fallbackAck) &&
    (!requirePresence || presence);
  const confirmPrerequisite = !quote ? "confirmNeedsQuote" : !exceptionReady ? "confirmNeedsReason" :
    intent === "fallback" && !fallbackAck ? "confirmNeedsFallback" :
      requirePresence && !presence ? "confirmNeedsPresence" : null;

  useEffect(() => () => {
    quoteRequest.current?.abort(); bookingRequest.current?.abort();
    if (activeCommand.current) detach(activeCommand.current);
  }, [detach]);
  useEffect(() => {
    setSelectedSource(null); setChoice(null); setFallbackAck(false);
    setQuoted(null);
  }, [date]);
  useEffect(() => { setPresence(false); }, [quoteKey]);
  useEffect(() => { if (notice) summary.current?.focus(); }, [notice]);

  function editSource(next: SourceChoice | null) {
    if (isLocked()) return;
    setSelectedSource(next); setChoice(null); setFallbackAck(false);
    if (next) {
      const scope = next.appointmentId + ":" + next.qualification.intended_service_date;
      if (reasonScope.current !== scope) setExceptionReason("");
      reasonScope.current = scope;
    }
    setQuoted(null); setNotice(null);
  }

  function editService(next: ServiceType) {
    if (isLocked()) return;
    setService(next); editSource(null); setExceptionReason(""); reasonScope.current = "";
  }

  function editDiscount(next: Discount) {
    if (isLocked()) return;
    setDiscount(next); setFallbackAck(false); setQuoted(null); setNotice(null);
  }

  function editIntent(next: "fallback" | "exception") {
    if (isLocked()) return;
    setChoice(next); setFallbackAck(false); setQuoted(null); setNotice(null);
  }

  function refreshFacts(scope: AbortSignal) {
    if (scope.aborted) return;
    setQuoted(null); setSelectedSource(null); setChoice(null); setFallbackAck(false);
    setSourceGeneration(previous => previous + 1);
    onRefresh(scope);
  }

  async function requestQuote() {
    if (!intent || !selection || !canQuote || quoteRequest.current || quoteBusy || isLocked() || locked || signal.aborted) return;
    const controller = new AbortController();
    quoteRequest.current = controller; setQuoteBusy(true); setQuoted(null); setNotice(null); setFallbackAck(false);
    const timeout = AbortSignal.timeout(15_000);
    const quoteScope = AbortSignal.any([controller.signal, signal]);
    const requestSignal = AbortSignal.any([quoteScope, timeout]);
    try {
      const quotedService = quoteService(intent);
      const query = new URLSearchParams({ service_type: quotedService,
        discount_type: discount.discount_type, discount_value: discount.discount_value });
      const { data: pricing } = await request<ApiEnvelope<{ price_quote: PriceQuote }>>("/api/settings/pricing?" + query, { signal: requestSignal });
      requestSignal.throwIfAborted();
      if (latestQuoteKey.current !== quoteKey || isLocked()) return;
      const currentQuote = validateQuote(pricing.price_quote, quotedService, discount);
      if (!quoteMatchesSource(currentQuote, source, selection)) {
        refreshFacts(quoteScope); setNotice("staleQuote"); return;
      }
      setQuoted({ key: quoteKey, quote: currentQuote });
    } catch (error) {
      if (!controller.signal.aborted && !signal.aborted && !isLocked() && latestQuoteKey.current === quoteKey) {
        if (error instanceof ApiError && error.status === 409) refreshFacts(quoteScope);
        setNotice(errorNotice(error));
      }
    } finally {
      if (quoteRequest.current === controller) {
        quoteRequest.current = null;
        if (!controller.signal.aborted && !signal.aborted) setQuoteBusy(false);
      }
    }
  }

  async function sendBooking(command: BookingCommand, retry?: UnknownBooking) {
    if (!patient || bookingRequest.current || signal.aborted) return;
    const attempt = begin(command);
    if (!attempt) return;
    activeCommand.current = command;
    const controller = new AbortController();
    bookingRequest.current = controller; setPending(true); setNotice(null);
    const timeout = AbortSignal.timeout(20_000);
    const commandScope = AbortSignal.any([controller.signal, signal, attempt]);
    const requestSignal = AbortSignal.any([commandScope, timeout]);
    let retainLock = !!retry;
    let receipt = retry?.receipt;
    try {
      if (retry && !receipt) {
        // A matching row is not proof of this command. Read current scope before the
        // identical-key replay, which resolves the authoritative stored receipt.
        const body = command.body as BookingBody;
        const query = new URLSearchParams({ patient_id: body.patient_id, service_date: body.service_date, limit: "25" });
        await request<ApiEnvelope<{ items: BookingReceipt[]; next_cursor: string | null }>>("/api/appointments?" + query, { signal: requestSignal });
      }
      if (!receipt) {
        const { data: booked } = await request<ApiEnvelope<BookingReceipt>>(command.path, {
          method: "POST", body: command.body, idempotencyKey: command.key, signal: requestSignal,
        });
        retainLock = true;
        receipt = validateReceipt(booked, command.body as BookingBody, expectedStatus, expectedClassification, expectedLane);
        rememberReceipt(command, receipt);
      }
      const { data: current } = await request<ApiEnvelope<BookingReceipt>>("/api/appointments/" + receipt.id, { signal: requestSignal });
      requestSignal.throwIfAborted();
      verifyFrozenSnapshot(current, receipt);
      onConfirmed({ receipt, patientName: patient.name_parts.join(" ") }); retainLock = false;
      onRefresh(commandScope);
    } catch (error) {
      if (controller.signal.aborted || signal.aborted || attempt.aborted) return;
      if (retainLock || timeout.aborted || isUnknownOutcome(error) ||
          (error instanceof ApiError && error.code === "IDEMPOTENCY_CONFLICT")) {
        retainLock = true; setUnknownBooking({ command, receipt }); setNotice("unknown");
      } else {
        if (error instanceof ApiError && error.status === 409) refreshFacts(commandScope);
        setNotice(errorNotice(error));
      }
    } finally {
      if (bookingRequest.current === controller) bookingRequest.current = null;
      if (!controller.signal.aborted && !signal.aborted && !attempt.aborted) {
        if (!retainLock) { finish(command); activeCommand.current = null; }
        setPending(false);
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit || !patient || !selection || !quote || !intent || isLocked() || locked || quoteBusy) return;
    const body = bookingBody({ patientId: patient.id, selection, intent, discount: {
      ...discount, discount_reason: discount.discount_reason?.trim() ?? null,
    }, quote, source, exceptionReason });
    if (requirePresence) body.physical_presence_confirmed = true;
    void sendBooking({ ...createCommand(endpoint, body), method: "POST" });
  }

  if (!patient || !selection || patient.archived) return <section className={styles.section}>
    {notice && <p ref={summary} tabIndex={-1} className={styles.error}>{t(notice)}</p>}
    {pending ? <p role="status">{t("pending")}</p> : unknownBooking ?
      <button type="button" className="button-secondary" onClick={() => void sendBooking(unknownBooking.command, unknownBooking)}>{t("reconcile")}</button> :
      <p className={styles.muted}>{t(patient?.archived ? "archived" : "selectPatientSlot")}</p>}
  </section>;

  return <form className={styles.section} onSubmit={submit} aria-busy={pending} aria-labelledby={uid + "-title"}>
    <h3 id={uid + "-title"}>{t("title")}</h3>
    {notice && <p ref={summary} tabIndex={-1} className={styles.error}>{t(notice)}</p>}
    <label className={styles.field}><span>{t("service")}</span>
      <select value={service} disabled={locked || quoteBusy} onChange={event => editService(event.target.value as ServiceType)}>
        <option value="NEW_EXAMINATION">{t("newExamination")}</option>
        <option value="FOLLOW_UP">{t("followUp")}</option>
      </select>
    </label>
    {service === "FOLLOW_UP" && <FollowupSource key={patient.id + ":" + date + ":" + sourceGeneration}
      patientId={patient.id} serviceDate={selection.serviceDate} disabled={locked || quoteBusy} onSource={editSource} />}
    {source && !source.qualification.preferential_available && <div className={styles.section}>
      <label><input type="radio" name={uid + "-intent"} checked={choice === "fallback"} disabled={locked || quoteBusy}
        onChange={() => editIntent("fallback")} /> {t("fallback")}</label>
      {exceptionAvailable && <label><input type="radio" name={uid + "-intent"} checked={choice === "exception"} disabled={locked || quoteBusy}
        onChange={() => editIntent("exception")} /> {t("newDate")}</label>}
      {intent === "exception" && <>
        <p className={styles.muted}>{t("newDateDescription")}</p>
        <label className={styles.field}><span>{t(session.role === "DOCTOR_OWNER" ? "exceptionReason" : "exceptionReasonOptional")}</span>
          <input dir="auto" autoComplete="off" required={session.role === "DOCTOR_OWNER"} disabled={locked || quoteBusy}
            aria-invalid={!exceptionReady || undefined} aria-describedby={!exceptionReady ? uid + "-exception-error" : undefined}
            value={exceptionReason} onChange={event => setExceptionReason(event.target.value)} />
        </label>
        {!exceptionReady && <p id={uid + "-exception-error"} className={styles.error}>{t("confirmNeedsReason")}</p>}
      </>}
    </div>}
    <ServicePrice discount={discount} onDiscount={editDiscount} quote={quote}
      disabled={locked} canQuote={canQuote} quoteBusy={quoteBusy}
      quotePrerequisite={quotePrerequisite ? t(quotePrerequisite) : null} onQuote={() => void requestQuote()} />
    {intent === "fallback" && <label><input type="checkbox" checked={fallbackAck} disabled={locked || quoteBusy || !quote}
      onChange={event => setFallbackAck(event.target.checked)} /> {t("fallbackAck")}</label>}
    {quote && <BookingReadback patient={patient} selection={selection} quote={quote} />}
    {requirePresence && <label><input type="checkbox" checked={presence} disabled={locked || quoteBusy || !quote}
      onChange={event => setPresence(event.target.checked)} /> {t("presenceConfirm")}</label>}
    {confirmPrerequisite && !locked && !quoteBusy &&
      <p className={styles.muted} id={uid + "-confirm-prerequisite"}>{t(confirmPrerequisite)}</p>}
    <div className={styles.actions}>
      <button type="submit" className="button-primary" disabled={!canSubmit || locked || quoteBusy}
        aria-describedby={confirmPrerequisite && !locked && !quoteBusy ? uid + "-confirm-prerequisite" : undefined}>{t(pending ? "pending" : "submit")}</button>
      {unknownBooking && <button type="button" className="button-secondary" disabled={pending}
        onClick={() => void sendBooking(unknownBooking.command, unknownBooking)}>{t("reconcile")}</button>}
    </div>
  </form>;
}
