"use client";

import { useId } from "react";
import { useLocale, useTranslations } from "next-intl";
import { formatCairoDate, formatCairoInstant, formatEGP } from "../../lib/format";
import { noDiscount, validDiscountReason, validDiscountValue, type BookingReceipt, type Discount, type DiscountType, type PriceQuote } from "./booking-model";
import styles from "./appointments.module.css";

type PriceProps = {
  discount: Discount; onDiscount: (discount: Discount) => void; quote: PriceQuote | null;
  disabled: boolean; canQuote: boolean; quoteBusy: boolean; onQuote: () => void; quotePrerequisite: string | null;
};

const discountLabel = { NONE: "none", FIXED: "fixed", PERCENT: "percent" } as const;

export function ServicePrice({ discount, onDiscount, quote, disabled, canQuote, quoteBusy, onQuote, quotePrerequisite }: PriceProps) {
  const t = useTranslations("booking");
  const uid = useId();
  const invalidValue = !validDiscountValue(discount);
  const invalidReason = !validDiscountReason(discount);
  return <section className={styles.section} aria-labelledby={uid + "-price"}>
    <h3 id={uid + "-price"}>{t("priceAndDiscount")}</h3>
    <div className={styles.fields}>
      <label className={styles.field}><span>{t("discount")}</span>
        <select disabled={disabled || quoteBusy} value={discount.discount_type} onChange={event => {
          const kind = event.target.value as DiscountType;
          onDiscount(kind === "NONE" ? noDiscount : { discount_type: kind, discount_value: "", discount_reason: "" });
        }}>
          {(["NONE", "FIXED", "PERCENT"] as const).map(kind => <option key={kind} value={kind}>{t(discountLabel[kind])}</option>)}
        </select>
      </label>
      {discount.discount_type !== "NONE" && <>
        <div className={styles.field}>
          <label className={styles.field}><span>{t("discountValue")} <bdi dir="ltr">({discount.discount_type === "FIXED" ? "EGP" : "%"})</bdi></span>
          <input type="text" inputMode="decimal" dir="ltr" autoComplete="off" required disabled={disabled || quoteBusy}
            aria-invalid={invalidValue || undefined} aria-describedby={uid + "-discount-hint"}
            value={discount.discount_value} onChange={event => onDiscount({ ...discount, discount_value: event.target.value })} />
          </label>
          <p id={uid + "-discount-hint"} className={invalidValue ? styles.error : styles.muted}>
            {t(discount.discount_type === "FIXED" ? "discountFixedFormat" : "discountPercentFormat")}
          </p>
        </div>
        <div className={`${styles.field} ${styles.full}`}>
          <label className={styles.field}><span>{t("discountReason")}</span>
            <input dir="auto" autoComplete="off" required disabled={disabled || quoteBusy} value={discount.discount_reason ?? ""}
              aria-invalid={invalidReason || undefined} aria-describedby={invalidReason ? uid + "-discount-reason-error" : undefined}
              onChange={event => onDiscount({ ...discount, discount_reason: event.target.value })} />
          </label>
          {invalidReason && <p id={uid + "-discount-reason-error"} className={styles.error}>{t("discountReasonRequired")}</p>}
        </div>
      </>}
    </div>
    <h3>{t("quote")}</h3>
    <p className={styles.muted}>{t("quoteDescription")}</p>
    {quotePrerequisite && <p className={styles.muted} id={uid + "-quote-prerequisite"}>{quotePrerequisite}</p>}
    <div className={styles.actions}>
      <button type="button" className="button-secondary" onClick={onQuote} disabled={disabled || !canQuote} aria-disabled={quoteBusy || undefined}
        aria-describedby={quotePrerequisite ? uid + "-quote-prerequisite" : undefined}>{t("quoteRequest")}</button>
    </div>
    <div role="status">
      {quoteBusy ? <p>{t("pending")}</p> : quote && <QuoteAmounts quote={quote} />}
    </div>
  </section>;
}

function QuoteAmounts({ quote }: { quote: PriceQuote }) {
  const t = useTranslations("booking");
  const locale = useLocale();
  return <dl className={styles.details}>
    <div><dt>{t("base")}</dt><dd className={styles.numeric}><bdi>{formatEGP(quote.base_egp, locale)}</bdi></dd></div>
    <div className={styles.netValue}><dt>{t("net")}</dt><dd className={styles.numeric}><bdi>{formatEGP(quote.net_egp, locale)}</bdi></dd></div>
    {quote.is_free && <div><dt>{t("free")}</dt><dd><bdi>{formatEGP(quote.net_egp, locale)}</bdi></dd></div>}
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
        <div><dt>{history("starts")}</dt><dd>{formatCairoInstant(receipt.starts_at, locale)}</dd></div>
        <div><dt>{history("ends")}</dt><dd>{formatCairoInstant(receipt.ends_at, locale)}</dd></div>
      </>}
      <div><dt>{t("service")}</dt><dd>{t(receipt.service_type === "FOLLOW_UP" ? "followUp" : "newExamination")}</dd></div>
      <div><dt>{t("base")}</dt><dd className={styles.numeric}><bdi>{formatEGP(receipt.base_egp, locale)}</bdi></dd></div>
      <div className={styles.netValue}><dt>{t("net")}</dt><dd className={styles.numeric}><bdi>{formatEGP(receipt.net_egp, locale)}</bdi></dd></div>
      <div><dt>{t("standardBase")}</dt><dd className={styles.numeric}><bdi>{formatEGP(receipt.creation_standard_base_egp, locale)}</bdi></dd></div>
      <div><dt>{t("discount")}</dt><dd>{t(discountLabel[receipt.discount_type])}</dd></div>
      <div><dt>{t("discountValue")}</dt><dd className={styles.numeric}>{receipt.discount_type === "PERCENT" ? <bdi dir="ltr">{receipt.discount_value}%</bdi> : <bdi>{formatEGP(receipt.discount_value, locale)}</bdi>}</dd></div>
      {receipt.discount_reason && <div><dt>{t("discountReason")}</dt><dd dir="auto">{receipt.discount_reason}</dd></div>}
      {receipt.is_free && <div><dt>{t("free")}</dt><dd><bdi>{formatEGP(receipt.net_egp, locale)}</bdi></dd></div>}
      <div><dt>{t("priceVersion")}</dt><dd className={styles.numeric}>{receipt.pricing_version}</dd></div>
    </dl>
  </section>;
}
