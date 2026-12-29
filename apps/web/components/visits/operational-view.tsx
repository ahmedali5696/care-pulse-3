"use client";

import { useId } from "react";
import { useLocale, useTranslations } from "next-intl";
import { formatCairoDate, formatCairoInstant } from "../../lib/format";
import type { VisitDetail } from "./visit-model";
import styles from "./visits.module.css";

/**
 * Receptionist/Manager operational projection. The server response carries no
 * Doctor narrative for these roles, and this view renders none: no clinical
 * fields, correction or exceptional cancellation.
 */
export function OperationalView({ visit }: { visit: VisitDetail }) {
  const t = useTranslations("visit");
  const locale = useLocale();
  const viewId = useId();
  return <section className={styles.panel} aria-labelledby={`${viewId}-title`}>
    <h2 id={`${viewId}-title`} tabIndex={-1}>{t("operationalTitle")}</h2>
    <p className={styles.muted}>{t("operationalIntro")}</p>
    <dl className={styles.details}>
      <div><dt>{t("status")}</dt>
        <dd>{t.has(`values.${visit.status}`) ? t(`values.${visit.status}`) : visit.status}</dd></div>
      <div><dt>{t("serviceDate")}</dt>
        <dd className={styles.numeric}>{formatCairoDate(visit.service_date, locale)}</dd></div>
      <div><dt>{t("admittedAt")}</dt>
        <dd className={styles.numeric}>{formatCairoInstant(visit.admitted_at, locale)}</dd></div>
    </dl>
    {visit.status === "In Examination" && <p className={styles.muted}>{t("uncertainNote")}</p>}
  </section>;
}
