"use client";

import { useLocale, useTranslations } from "next-intl";
import { ApiError } from "../../lib/api";
import { formatCairoDate } from "../../lib/format";
import type { ReadPatient } from "./patient-model";
import styles from "./patients.module.css";

export type PatientQuery = { name: string; phone: string; archived: boolean; cursor?: string };
export type PatientListError = "denied" | "throttled" | "unavailable";

export function patientListPath(query: PatientQuery) {
  const parameters = new URLSearchParams({ archived: String(query.archived), limit: "25" });
  if (query.name) parameters.set("name", query.name);
  if (query.phone) parameters.set("phone", query.phone);
  if (query.cursor) parameters.set("cursor", query.cursor);
  return "/api/patients?" + parameters.toString();
}

export function patientListError(error: unknown): PatientListError {
  if (error instanceof ApiError) {
    if ([401, 403, 404].includes(error.status)) return "denied";
    if (error.status === 429) return "throttled";
  }
  return "unavailable";
}

export function PatientChoiceIdentity({ patient }: { patient: ReadPatient }) {
  const t = useTranslations("patientRegistry");
  const locale = useLocale();
  return <div className={styles.identity}>
    <h3><bdi>{patient.name_parts.join(" ")}</bdi></h3>
    <span>{t("rawPhone")}: {patient.phone_raw === null ? t("notRecorded") : <bdi dir="ltr" className={styles.numeric}>{patient.phone_raw}</bdi>}</span>
    <span>{t("normalizedPhone")}: {patient.phone_normalized === null ? t("notRecorded") : <bdi dir="ltr" className={styles.numeric}>{patient.phone_normalized}</bdi>}</span>
    {patient.date_of_birth !== null
      ? <span>{t("birthDate")}: <time dateTime={patient.date_of_birth}>{formatCairoDate(patient.date_of_birth, locale)}</time></span>
      : <span>{t("declaredAge")}: {patient.declared_age === null ? t("notRecorded") : <bdi dir="ltr" className={styles.numeric}>{patient.declared_age}</bdi>} · {t("referenceDate")}: {patient.age_reference_date ? <time dateTime={patient.age_reference_date}>{formatCairoDate(patient.age_reference_date, locale)}</time> : t("notRecorded")}</span>}
    <span>{t(patient.archived ? "archived" : "active")}</span>
    <span className={styles.muted}>{t("recordId")}: <bdi dir="ltr" className={styles.numeric}>{patient.id}</bdi></span>
  </div>;
}
