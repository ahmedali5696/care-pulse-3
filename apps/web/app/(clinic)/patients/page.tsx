"use client";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, apiRequest, type ApiEnvelope } from "../../../lib/api";
import { formatCairoDate } from "../../../lib/format";
import { useProtectedSession } from "../../../components/clinic-shell";
import { PatientForm } from "../../../components/patients/patient-form";
import type { PatientPage, ReadPatient } from "../../../components/patients/patient-model";
import styles from "../../../components/patients/patients.module.css";

type Filters = { name: string; phone: string; archived: boolean };
type Query = Filters & { cursor?: string };
type Listing = { query: Query; page?: PatientPage; error?: "denied" | "throttled" | "unavailable" };
const activeFilters: Filters = { name: "", phone: "", archived: false };

function listPath(query: Query) {
  const parameters = new URLSearchParams({ archived: String(query.archived), limit: "25" });
  if (query.name) parameters.set("name", query.name);
  if (query.phone) parameters.set("phone", query.phone);
  if (query.cursor) parameters.set("cursor", query.cursor);
  return "/api/patients?" + parameters.toString();
}

function listError(error: unknown): Listing["error"] {
  if (error instanceof ApiError) {
    if ([401, 403, 404].includes(error.status)) return "denied";
    if (error.status === 429) return "throttled";
  }
  return "unavailable";
}

function PatientChoice({ patient }: { patient: ReadPatient }) {
  const t = useTranslations("patientRegistry");
  const locale = useLocale();
  return <li className={styles.row}>
    <div className={styles.identity}>
      <h3><bdi>{patient.name_parts.join(" ")}</bdi></h3>
      <span>{t("recordId")}: <bdi className={styles.numeric}>{patient.id}</bdi></span>
      <span>{t("rawPhone")}: <bdi dir="ltr" className={styles.numeric}>{patient.phone_raw ?? t("notRecorded")}</bdi></span>
      <span>{t("normalizedPhone")}: <bdi dir="ltr" className={styles.numeric}>{patient.phone_normalized ?? t("notRecorded")}</bdi></span>
      {patient.date_of_birth !== null
        ? <span>{t("birthDate")}: <time dateTime={patient.date_of_birth}>{formatCairoDate(patient.date_of_birth, locale)}</time></span>
        : <span>{t("declaredAge")}: <bdi className={styles.numeric}>{patient.declared_age ?? t("notRecorded")}</bdi> · {t("referenceDate")}: {patient.age_reference_date ? <time dateTime={patient.age_reference_date}>{formatCairoDate(patient.age_reference_date, locale)}</time> : t("notRecorded")}</span>}
      <span className={styles.muted}>{t(patient.archived ? "archived" : "active")}</span>
    </div>
    <Link className="button-secondary" href={"/patients/" + patient.id} prefetch={false} aria-label={t("openNamed", { name: patient.name_parts.join(" "), id: patient.id })}>{t("openPatient")}</Link>
  </li>;
}

export default function PatientDirectory() {
  const t = useTranslations("patientRegistry");
  const { signal } = useProtectedSession();
  const [mounted, setMounted] = useState(false);
  const [filters, setFilters] = useState<Filters>(activeFilters);
  const [query, setQuery] = useState<Query>(activeFilters);
  const [listing, setListing] = useState<Listing | null>(null);
  const [registration, setRegistration] = useState(false);
  const [registered, setRegistered] = useState<ReadPatient | null>(null);
  const registrationHeading = useRef<HTMLElement>(null);
  const registrationButton = useRef<HTMLButtonElement>(null);
  const savedLink = useRef<HTMLAnchorElement>(null);
  const current = listing?.query === query ? listing : null;
  const page = current?.page;
  const filtersChanged = filters.name !== query.name || filters.phone !== query.phone || filters.archived !== query.archived;

  useEffect(() => setMounted(true), []);
  useEffect(() => {
    if (filtersChanged) return;
    const controller = new AbortController();
    const readSignal = AbortSignal.any([signal, controller.signal]);
    async function load() {
      try {
        const { data: patients } = await apiRequest<ApiEnvelope<PatientPage>>(listPath(query), { signal: readSignal });
        if (!readSignal.aborted) setListing({ query, page: patients });
      } catch (error) {
        if (!readSignal.aborted) setListing({ query, error: listError(error) });
      }
    }
    void load();
    return () => controller.abort();
  }, [query, signal, filtersChanged]);

  useEffect(() => {
    if (registration) registrationHeading.current?.focus();
    else if (registered) savedLink.current?.focus();
    else registrationButton.current?.focus();
  }, [registration, registered]);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery({ ...filters });
  }

  function registeredPatient(patient: ReadPatient) {
    setRegistered(patient);
    setRegistration(false);
    setQuery({ ...filters });
  }

  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      {mounted && !registration && <button ref={registrationButton} type="button" className="button-primary" onClick={() => { setRegistered(null); setRegistration(true); }}>{t("register")}</button>}
    </header>
    {registered && <div className={styles.status} role="status">
      <p>{t("registered", { name: registered.name_parts.join(" ") })}</p>
      <Link ref={savedLink} href={"/patients/" + registered.id} prefetch={false}>{t("openPatient")}</Link>
    </div>}
    {registration && <section ref={registrationHeading} tabIndex={-1} aria-label={t("register")}>
      <PatientForm onSaved={registeredPatient} onCancel={() => setRegistration(false)} />
    </section>}
    {mounted && <form method="post" className={styles.toolbar} onSubmit={search}>
      <label className={styles.field}><span>{t("searchName")}</span><input type="search" autoComplete="off" value={filters.name} onChange={event => setFilters({ ...filters, name: event.target.value })} /></label>
      <label className={styles.field}><span>{t("searchPhone")}</span><input type="tel" dir="ltr" autoComplete="off" value={filters.phone} onChange={event => setFilters({ ...filters, phone: event.target.value })} /></label>
      <label className={styles.field}><span>{t("recordStatus")}</span><select value={String(filters.archived)} onChange={event => setFilters({ ...filters, archived: event.target.value === "true" })}><option value="false">{t("active")}</option><option value="true">{t("archived")}</option></select></label>
      <button type="submit" className="button-secondary">{t("search")}</button>
    </form>}
    <section className={styles.panel} aria-labelledby="patient-results" aria-busy={!current && !filtersChanged}>
      <h2 id="patient-results">{t("results")}</h2>
      {filtersChanged ? <p role="status" className={styles.muted}>{t("applyFilters")}</p> : !current
        ? <p role="status">{t("loading")}</p> : current.error
        ? <div className={styles.error} role="alert"><p>{t(current.error)}</p><button className="button-secondary" onClick={() => setQuery({ ...query })}>{t("retry")}</button></div> : page && <>
          <p className={styles.muted} role="status">{t(page.items.length ? "choosePatient" : "empty")}</p>
          <ul className={styles.list}>{page.items.map(patient => <PatientChoice key={patient.id} patient={patient} />)}</ul>
          <div className={styles.actions}>
            {query.cursor && <button className="button-secondary" onClick={() => setQuery({ ...filters })}>{t("firstPage")}</button>}
            {page.next_cursor && <button className="button-secondary" onClick={() => setQuery({ ...filters, cursor: page.next_cursor! })}>{t("nextPage")}</button>}
          </div>
        </>}
    </section>
  </div>;
}
