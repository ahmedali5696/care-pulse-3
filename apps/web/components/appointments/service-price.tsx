"use client";

import { useId } from "react";
import { useLocale, useTranslations } from "next-intl";
import { formatCairoDate, formatCairoInstant, formatEGP } from "../../lib/format";
import { noDiscount, validDiscountValue, type BookingReceipt, type Discount, type DiscountType, type PriceQuote } from "./booking-model";
import styles from "./appointments.module.css";

type PriceProps = {
  discount: Discount; onDiscount: (discount: Discount) => void; quote: PriceQuote | null;
  disabled: boolean; canQuote: boolean; quoteBusy: boolean; onQuote: () => void;
};

const discountLabel = { NONE: "none", FIXED: "fixed", PERCENT: "percent" } as const;

export function ServicePrice({ discount, onDiscount, quote, disabled, canQuote, quoteBusy, onQuote }: PriceProps) {
  const t = useTranslations("booking");
  const uid = useId();
  const invalidValue = !!discount.discount_value && !validDiscountValue(discount);
  return <section className={styles.section} aria-labelledby={uid + "-price"}>
    <h3 id={uid + "-price"}>{t("discount")}</h3>
    <div className={styles.fields}>
      <label className={styles.field}><span>{t("discount")}</span>
        <select disabled={disabled} value={discount.discount_type} onChange={event => {
          const kind = event.target.value as DiscountType;
          onDiscount(kind === "NONE" ? noDiscount : { discount_type: kind, discount_value: "", discount_reason: "" });
        }}>
          {(["NONE", "FIXED", "PERCENT"] as const).map(kind => <option key={kind} value={kind}>{t(discountLabel[kind])}</option>)}
        </select>
      </label>
      {discount.discount_type !== "NONE" && <>
        <label className={styles.field}><span>{t("discountValue")} ({discount.discount_type === "FIXED" ? "EGP" : "%"})</span>
          <input type="text" inputMode="decimal" dir="ltr" autoComplete="off" required disabled={disabled}
            aria-invalid={invalidValue || undefined} aria-describedby={invalidValue ? uid + "-discount-error" : undefined}
            value={discount.discount_value} onChange={event => onDiscount({ ...discount, discount_value: event.target.value })} />
          {invalidValue && <span id={uid + "-discount-error"} className={styles.error}>{t("invalid")}</span>}
        </label>
        <label className={`${styles.field} ${styles.full}`}><span>{t("discountReason")}</span>
          <input dir="auto" autoComplete="off" required disabled={disabled} value={discount.discount_reason ?? ""}
            onChange={event => onDiscount({ ...discount, discount_reason: event.target.value })} />
        </label>
      </>}
    </div>
    <h3>{t("quote")}</h3>
    <p className={styles.muted}>{t("quoteDescription")}</p>
    {quote && <QuoteAmounts quote={quote} />}
    <div className={styles.actions}>
      <button type="button" className="button-secondary" onClick={onQuote} disabled={disabled || !canQuote || quoteBusy}>{t("quoteRequest")}</button>
      {quoteBusy && <span role="status">{t("pending")}</span>}
    </div>
  </section>;
}

function QuoteAmounts({ quote }: { quote: PriceQuote }) {
  const t = useTranslations("booking");
  const locale = useLocale();
  return <dl className={styles.details} aria-live="polite">
    <div><dt>{t("base")}</dt><dd className={styles.numeric}>{formatEGP(quote.base_egp, locale)}</dd></div>
    <div><dt>{t("net")}</dt><dd className={styles.numeric}>{formatEGP(quote.net_egp, locale)}</dd></div>
    {quote.is_free && <div><dt>{t("free")}</dt><dd>{formatEGP(quote.net_egp, locale)}</dd></div>}
  </dl>;
}

export function ServiceSnapshot({ receipt }: { receipt: BookingReceipt }) {
  const t = useTranslations("booking");
  const history = useTranslations("patientHistory");
  const locale = useLocale();
  const uid = useId();
  return <section className={styles.section} aria-labelledby={uid + "-snapshot"}>
    <h3 id={uid + "-snapshot"}>{t("snapshot")}</h3>
    <p className={styles.muted}>{t("snapshotDescription")}</p>
    <dl className={styles.details}>
      <div><dt>{t("appointmentNumber")}</dt><dd className={styles.numeric}>{receipt.number}</dd></div>
      <div><dt>{history("date")}</dt><dd>{formatCairoDate(receipt.service_date, locale)}</dd></div>
      <div><dt>{history("bookingMode")}</dt><dd>{history(receipt.booking_mode === "OPEN" ? "values.OPEN" : "values.EXACT_TIME")}</dd></div>
      {receipt.starts_at && receipt.ends_at && <>
        <div><dt>{history("starts")}</dt><dd>{formatCairoInstant(new Date(receipt.starts_at).toISOString(), locale)}</dd></div>
        <div><dt>{history("ends")}</dt><dd>{formatCairoInstant(new Date(receipt.ends_at).toISOString(), locale)}</dd></div>
      </>}
      <div><dt>{t("service")}</dt><dd>{t(receipt.service_type === "FOLLOW_UP" ? "followUp" : "newExamination")}</dd></div>
      <div><dt>{t("base")}</dt><dd className={styles.numeric}>{formatEGP(receipt.base_egp, locale)}</dd></div>
      <div><dt>{t("net")}</dt><dd className={styles.numeric}>{formatEGP(receipt.net_egp, locale)}</dd></div>
      <div><dt>{t("standardBase")}</dt><dd className={styles.numeric}>{formatEGP(receipt.creation_standard_base_egp, locale)}</dd></div>
      <div><dt>{t("discount")}</dt><dd>{t(discountLabel[receipt.discount_type])}</dd></div>
      <div><dt>{t("discountValue")}</dt><dd className={styles.numeric}>{receipt.discount_type === "PERCENT" ? <bdi>{receipt.discount_value}%</bdi> : formatEGP(receipt.discount_value, locale)}</dd></div>
      {receipt.discount_reason && <div><dt>{t("discountReason")}</dt><dd dir="auto">{receipt.discount_reason}</dd></div>}
      {receipt.is_free && <div><dt>{t("free")}</dt><dd>{formatEGP(receipt.net_egp, locale)}</dd></div>}
      <div><dt>{t("priceVersion")}</dt><dd className={styles.numeric}>{receipt.pricing_version}</dd></div>
    </dl>
  </section>;
}
