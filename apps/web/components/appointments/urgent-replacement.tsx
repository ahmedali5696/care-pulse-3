"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { ApiError, createCommand, type ApiEnvelope } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import { SlotPicker, cairoToday, type SlotSelection } from "./calendar";
import { discountReady, noDiscount, validateUrgentQuote,
  type AppointmentDetail, type CancellationControl, type Discount, type PriceQuote } from "./booking-model";
import { useGuardedCommand } from "./guarded-command";
import { ServicePrice } from "./service-price";
import styles from "./appointments.module.css";

type Props = {
  detail: AppointmentDetail; control: CancellationControl | null; queueRevision: number | null;
  factsBusy: boolean;
  onRefreshFacts: (scope: AbortSignal) => void; onRejected: (notice: Notice) => void;
  onReplaced: (receipt: ReplacementReceipt) => void;
};
type ReplacementReceipt = {
  appointment_id: string; status: string; appointment_revision: number;
  replacement_appointment_id: string; new_status: string; new_appointment_revision: number;
  new_number: number; new_base_egp: string; new_net_egp: string;
};
type Notice = "unknown" | "conflict" | "invalid" | "unavailable" | "denied" | "throttled";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function errorNotice(error: unknown): Notice {
  if (error instanceof ApiError) {
    if (error.status === 422) return "invalid";
    if ([401, 403, 404].includes(error.status)) return "denied";
    if (error.status === 409) return "conflict";
    if (error.status === 429) return "throttled";
  }
  return "unavailable";
}

export function UrgentReplacement({ detail, control, queueRevision, factsBusy, onRefreshFacts, onRejected, onReplaced }: Props) {
  const t = useTranslations("intake");
  const booking = useTranslations("booking");
  const change = useTranslations("individualChange");
  const { session, signal, request, recovery } = useProtectedSession();
  const uid = useId();
  const [discount, setDiscount] = useState<Discount>(noDiscount);
  const [quoted, setQuoted] = useState<{ key: string; quote: PriceQuote } | null>(null);
  const [quoteBusy, setQuoteBusy] = useState(false);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [generation, setGeneration] = useState(0);
  const [reason, setReason] = useState("");
  const [confirmReplace, setConfirmReplace] = useState("");
  const [presence, setPresence] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const quoteRequest = useRef<AbortController | null>(null);
  const summary = useRef<HTMLParagraphElement | null>(null);
  const command = useGuardedCommand<ReplacementReceipt>();
  const locked = command.pending || !!command.unknown || recovery.locked || factsBusy;
  const quoteKey = JSON.stringify({ discount, selection, id: detail.id, revision: detail.revision, queueRevision });
  const latestQuoteKey = useRef(quoteKey);
  latestQuoteKey.current = quoteKey;
  const quote = quoted?.key === quoteKey ? quoted.quote : null;
  const reasonReady = !!reason.trim() && ![...reason].some(character => character.charCodeAt(0) < 32);
  const queueReady = detail.status !== "Waiting" || queueRevision !== null;
  const controlReady = detail.service_type !== "FOLLOW_UP" || control !== null;
  const canQuote = session.role === "RECEPTIONIST" && detail.service_date === cairoToday() &&
    selection?.serviceDate === detail.service_date && discountReady(discount);
  const canSubmit = canQuote && !!quote && reasonReady && queueReady && controlReady &&
    confirmReplace === "REPLACE" && presence && !locked && !quoteBusy;

  useEffect(() => { if (notice || command.unknown) summary.current?.focus(); }, [notice, command.unknown]);
  useEffect(() => () => quoteRequest.current?.abort(), []);
  useEffect(() => { setPresence(false); setConfirmReplace(""); }, [quoteKey]);
  useEffect(() => {
    if (!factsBusy) return;
    // Refreshed or rejected facts invalidate the quote and every confirmation
    // bound to it; staff must request and confirm again.
    quoteRequest.current?.abort();
    quoteRequest.current = null;
    setQuoteBusy(false);
    setQuoted(null); setSelection(null); setPresence(false); setConfirmReplace("");
    setGeneration(previous => previous + 1);
  }, [factsBusy]);

  function refreshSelection() {
    if (recovery.isLocked()) return;
    setSelection(null); setQuoted(null); setPresence(false); setConfirmReplace(""); setGeneration(previous => previous + 1);
  }

  async function requestQuote() {
    if (!canQuote || quoteRequest.current || quoteBusy || recovery.isLocked() || signal.aborted) return;
    const controller = new AbortController();
    quoteRequest.current = controller; setQuoteBusy(true); setQuoted(null); setNotice(null);
    setPresence(false); setConfirmReplace("");
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    try {
      const query = new URLSearchParams({ classification: "URGENT", service_type: "NEW_EXAMINATION",
        discount_type: discount.discount_type, discount_value: discount.discount_value });
      const { data: pricing } = await request<ApiEnvelope<{ price_quote: PriceQuote }>>(
        "/api/settings/pricing?" + query, { signal: requestSignal });
      requestSignal.throwIfAborted();
      if (latestQuoteKey.current !== quoteKey || recovery.isLocked()) return;
      setQuoted({ key: quoteKey, quote: validateUrgentQuote(pricing.price_quote, discount) });
    } catch (error) {
      if (!controller.signal.aborted && !signal.aborted && !recovery.isLocked() && latestQuoteKey.current === quoteKey) {
        if (error instanceof ApiError && error.status === 409) onRejected(errorNotice(error));
        else setNotice(errorNotice(error));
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
    if (!canSubmit || !selection || !quote) return;
    const body: Record<string, unknown> = {
      expected_appointment_revision: detail.revision,
      reason: reason.trim(),
      confirmation: confirmReplace,
      physical_presence_confirmed: true,
      discount: { ...discount, discount_reason: discount.discount_reason?.trim() ?? null },
      expected_base_egp: quote.base_egp, expected_net_egp: quote.net_egp,
      expected_price_revision: quote.price_revision,
      expected_schedule_revision: selection.scheduleRevision,
    };
    if (detail.status === "Waiting" && queueRevision !== null) body.expected_queue_day_revision = queueRevision;
    if (detail.service_type === "FOLLOW_UP" && control) {
      body.expected_claim_revision = control.claim_revision;
      body.expected_source_revision = control.source_decision_revision;
      body.expected_authorization_revision = control.authorization_revision;
    }
    if (selection.capacityRevision !== undefined) body.expected_capacity_revision = selection.capacityRevision;
    if (selection.startsAt && selection.endsAt) { body.starts_at = selection.startsAt; body.ends_at = selection.endsAt; }
    command.send({ ...createCommand("/api/appointments/" + detail.id + "/replace-urgent", body), method: "POST" }, {
      validate: receipt => {
        if (!receipt || receipt.appointment_id !== detail.id || receipt.status !== "Cancelled" ||
            receipt.appointment_revision !== detail.revision + 1 ||
            !UUID.test(receipt.replacement_appointment_id) || receipt.replacement_appointment_id === detail.id ||
            receipt.new_status !== "Waiting" || receipt.new_appointment_revision !== 0 ||
            !Number.isSafeInteger(receipt.new_number) || receipt.new_number < 1 ||
            receipt.new_base_egp !== quote.base_egp || receipt.new_net_egp !== quote.net_egp) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        return receipt;
      },
      verify: async (receipt, verifySignal, read) => {
        const { data: created } = await read<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + receipt.replacement_appointment_id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        if (created.id !== receipt.replacement_appointment_id || created.status !== "Waiting" ||
            created.patient_id !== detail.patient_id || created.service_date !== detail.service_date ||
            created.classification !== "URGENT" || created.base_egp !== quote.base_egp ||
            created.net_egp !== quote.net_egp || created.number !== receipt.new_number) {
          throw new ApiError(503, "UNAVAILABLE");
        }
        const { data: original } = await read<ApiEnvelope<AppointmentDetail>>(
          "/api/appointments/" + detail.id, { signal: verifySignal });
        verifySignal.throwIfAborted();
        if (original.id !== detail.id || original.status !== "Cancelled" || original.revision !== receipt.appointment_revision ||
            original.service_date !== detail.service_date || original.number !== detail.number) throw new ApiError(503, "UNAVAILABLE");
        return { kind: "appointment", detail: created };
      },
      reconcile: async (reconcileSignal, read) => {
        await read<ApiEnvelope<AppointmentDetail>>("/api/appointments/" + detail.id, { signal: reconcileSignal });
      },
      onConfirmed: receipt => { onRefreshFacts(signal); onReplaced(receipt); },
      onDefinitiveError: error => onRejected(errorNotice(error)),
    });
    setNotice(null);
  }

  return <form className={styles.section} onSubmit={submit} aria-busy={command.pending} aria-labelledby={uid + "-replacement"}>
    <h3 id={uid + "-replacement"}>{t("replacementTitle")}</h3>
    <p className={styles.muted}>{t("replacementDescription")}</p>
    {(notice || command.unknown) && <p ref={summary} tabIndex={-1} role="alert" className={styles.error}>{command.unknown ? change("unknown") : t(notice!)}</p>}
    {!queueReady && <p className={styles.muted}>{change("queueEvidenceUnavailable")}</p>}
    {!controlReady && <p className={styles.error}>{change("cancelEvidenceUnavailable")}</p>}
    <SlotPicker date={detail.service_date} generation={generation} refreshScope={signal}
      selection={selection} locked={locked || quoteBusy}
      onSelect={next => { if (!recovery.isLocked()) { setSelection(next); setQuoted(null); setNotice(null); } }}
      onRefresh={refreshSelection} />
    <ServicePrice discount={discount} onDiscount={next => {
      if (recovery.isLocked()) return;
      setDiscount(next); setQuoted(null); setNotice(null);
    }} quote={quote} disabled={locked} canQuote={canQuote && !locked} quoteBusy={quoteBusy}
      quotePrerequisite={!selection ? booking("quoteNeedsDiscount") : !discountReady(discount) ? t("quoteNeedsDiscount") : null}
      onQuote={() => void requestQuote()} />
    <label className={styles.field}><span>{t("replacementReason")}</span>
      <input dir="auto" autoComplete="off" required disabled={locked || quoteBusy}
        aria-invalid={!reasonReady || undefined} value={reason}
        onChange={event => setReason(event.target.value)} />
    </label>
    {!reasonReady && <p className={styles.error}>{change("reasonRequired")}</p>}
    <label className={styles.field}><span>{t("replacementConfirm")}</span>
      <input dir="ltr" autoComplete="off" required disabled={locked || quoteBusy || !quote} value={confirmReplace}
        aria-invalid={confirmReplace !== "REPLACE" || undefined} onChange={event => setConfirmReplace(event.target.value)} />
    </label>
    <label><input type="checkbox" checked={presence} disabled={locked || quoteBusy || !quote}
      onChange={event => setPresence(event.target.checked)} /> {t("presence")}</label>
    <div className={styles.actions}>
      <button type="submit" className="button-primary" disabled={!canSubmit}>
        {t(command.pending ? "pending" : "replacementSubmit")}</button>
      {command.unknown && <button type="button" className="button-secondary" disabled={command.pending}
        onClick={() => command.reconcile(command.unknown!)}>{t("reconcile")}</button>}
    </div>
  </form>;
}
