"use client";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type MouseEvent } from "react";
import { useTranslations } from "next-intl";
import type { ApiEnvelope } from "../../../lib/api";
import { useProtectedSession } from "../../../components/clinic-shell";
import { PatientForm } from "../../../components/patients/patient-form";
import type { PatientPage, ReadPatient } from "../../../components/patients/patient-model";
import { PatientChoiceIdentity, patientListPath, patientListError, type PatientListError, type PatientQuery } from "../../../components/patients/patient-choice";
import styles from "../../../components/patients/patients.module.css";

type Filters = { name: string; phone: string; archived: boolean };
type Query = PatientQuery;
type Listing = { query: Query; page?: PatientPage; error?: PatientListError };
const activeFilters: Filters = { name: "", phone: "", archived: false };

function PatientChoice({ patient, onOpen }: { patient: ReadPatient; onOpen: (id: string) => void }) {
  const t = useTranslations("patientRegistry");
  const { recovery } = useProtectedSession();
  return <li className={styles.row}>
    <PatientChoiceIdentity patient={patient} />
    <Link className="button-secondary" href={"/patients/" + patient.id} prefetch={false} aria-disabled={recovery.locked} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); else onOpen(patient.id); }} aria-label={t("openNamed", { name: patient.name_parts.join(" "), id: patient.id })}>{t("openPatient")}</Link>
  </li>;
}

export default function PatientDirectory() {
  const t = useTranslations("patientRegistry");
  const { signal, request, recovery, ready, directoryReturn } = useProtectedSession();
  const { isLocked, locked } = recovery;
  const [mounted, setMounted] = useState(false);
  const [filters, setFilters] = useState<Filters>(activeFilters);
  const [query, setQuery] = useState<Query>(activeFilters);
  const [trail, setTrail] = useState<(string | undefined)[]>([undefined]);
  const [listing, setListing] = useState<Listing | null>(null);
  const [registration, setRegistration] = useState(false);
  const [registered, setRegistered] = useState<ReadPatient | null>(null);
  const registrationHeading = useRef<HTMLElement>(null);
  const registrationButton = useRef<HTMLButtonElement>(null);
  const emptyRegistrationButton = useRef<HTMLButtonElement>(null);
  const registrationFromEmpty = useRef(false);
  const savedLink = useRef<HTMLAnchorElement>(null);
  const resultsHeading = useRef<HTMLHeadingElement>(null);
  const returnFocus = useRef<string | null>(null);
  const current = listing?.query === query ? listing : null;
  const page = current?.page;
  const filtersChanged = filters.name !== query.name || filters.phone !== query.phone || filters.archived !== query.archived;
  const unfiltered = !query.name && !query.phone && !query.archived && !query.cursor;
  const empty = !filtersChanged && page?.items.length === 0;

  useEffect(() => {
    const saved = directoryReturn.current;
    directoryReturn.current = null;
    if (saved && !signal.aborted && !isLocked()) {
      const { name, phone, archived } = saved.query;
      setFilters({ name, phone, archived });
      setQuery(saved.query);
      setTrail(saved.trail);
      returnFocus.current = saved.patientId;
    }
    setMounted(true);
  }, [directoryReturn, signal, isLocked]);
  useEffect(() => {
    if (!mounted || filtersChanged) return;
    const controller = new AbortController();
    const readSignal = AbortSignal.any([signal, controller.signal, AbortSignal.timeout(15_000)]);
    async function load() {
      try {
        const { data: patients } = await request<ApiEnvelope<PatientPage>>(patientListPath(query), { signal: readSignal });
        readSignal.throwIfAborted();
        setListing({ query, page: patients });
      } catch (error) {
        if (!signal.aborted && !controller.signal.aborted) setListing({ query, error: patientListError(error) });
      }
    }
    void load();
    return () => controller.abort();
  }, [mounted, query, signal, filtersChanged, request]);

  useEffect(() => {
    if (returnFocus.current) return;
    if (registration) registrationHeading.current?.focus();
    else if (registered) savedLink.current?.focus();
    else (registrationFromEmpty.current ? emptyRegistrationButton.current ?? registrationButton.current : registrationButton.current)?.focus();
  }, [registration, registered]);

  useEffect(() => {
    const selected = returnFocus.current;
    if (!selected || !ready || !current || locked || signal.aborted) return;
    const frame = requestAnimationFrame(() => {
      if (signal.aborted || isLocked() || returnFocus.current !== selected) return;
      returnFocus.current = null;
      if (filtersChanged || registration) return;
      const heading = resultsHeading.current;
      const link = Array.from(heading?.parentElement?.querySelectorAll<HTMLAnchorElement>("a[href]") ?? [])
        .find(anchor => anchor.getAttribute("href") === "/patients/" + selected);
      if (document.activeElement === document.body || document.activeElement === document.getElementById("clinic-content")) (link ?? heading)?.focus();
    });
    return () => cancelAnimationFrame(frame);
  }, [ready, current, filtersChanged, registration, locked, isLocked, signal]);

  function rememberSelection(patientId: string) {
    if (signal.aborted || recovery.isLocked() || filtersChanged || !current?.page) return;
    directoryReturn.current = { query, trail, patientId };
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (recovery.isLocked()) return;
    returnFocus.current = null;
    setTrail([undefined]);
    setQuery({ ...filters });
  }

  function clearFilters() {
    if (recovery.isLocked()) return;
    returnFocus.current = null;
    resultsHeading.current?.focus();
    setFilters(activeFilters);
    setTrail([undefined]);
    setQuery({ ...activeFilters });
  }

  function openRegistration(event: MouseEvent<HTMLButtonElement>) {
    if (recovery.isLocked()) return;
    returnFocus.current = null;
    registrationFromEmpty.current = event.currentTarget === emptyRegistrationButton.current;
    setRegistered(null);
    setRegistration(true);
  }

  function changePage(cursors: (string | undefined)[]) {
    if (recovery.isLocked() || filtersChanged || !current) return;
    setTrail(cursors);
    setQuery({ ...filters, cursor: cursors.at(-1) });
  }

  function registeredPatient(patient: ReadPatient, commandSignal: AbortSignal) {
    if (signal.aborted || commandSignal.aborted) return;
    setRegistered(patient);
    setRegistration(false);
    setTrail([undefined]);
    setQuery({ ...filters });
  }

  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      {mounted && !registration && <button ref={registrationButton} type="button" className="button-primary" disabled={recovery.locked} onClick={openRegistration}>{t("register")}</button>}
    </header>
    <div className={registered ? styles.status : styles.quietStatus}>
      <p role="status">{registered ? t.rich("registered", { name: registered.name_parts.join(" "), patient: chunks => <bdi>{chunks}</bdi> }) : ""}</p>
      {registered && <Link ref={savedLink} href={"/patients/" + registered.id} prefetch={false} aria-disabled={recovery.locked} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }}>{t("openPatient")}</Link>}
    </div>
    {registration && <section ref={registrationHeading} tabIndex={-1} aria-label={t("register")}>
      <PatientForm onSaved={registeredPatient} onCancel={() => { if (!recovery.isLocked()) setRegistration(false); }} />
    </section>}
    {mounted && <form method="post" className={styles.toolbar} onSubmit={search}>
      <label className={styles.field}><span>{t("searchName")}</span><input type="search" dir="auto" autoComplete="off" value={filters.name} disabled={recovery.locked} onChange={event => { if (!recovery.isLocked()) setFilters({ ...filters, name: event.target.value }); }} /></label>
      <label className={styles.field}><span>{t("searchPhone")}</span><input type="tel" dir="ltr" autoComplete="off" value={filters.phone} disabled={recovery.locked} onChange={event => { if (!recovery.isLocked()) setFilters({ ...filters, phone: event.target.value }); }} /></label>
      <label className={styles.field}><span>{t("recordStatus")}</span><select value={String(filters.archived)} disabled={recovery.locked} onChange={event => { if (!recovery.isLocked()) setFilters({ ...filters, archived: event.target.value === "true" }); }}><option value="false">{t("active")}</option><option value="true">{t("archived")}</option></select></label>
      <button type="submit" className="button-secondary" disabled={recovery.locked}>{t("search")}</button>
    </form>}
    <section className={styles.panel} aria-labelledby="patient-results">
      <h2 id="patient-results" ref={resultsHeading} tabIndex={-1}>{t("results")}</h2>
      <p role="status" className={!filtersChanged && current?.error ? styles.error : styles.muted}>
        {!filtersChanged && !!page?.items.length && <>{t("pageCount", { count: page.items.length })} </>}
        {t(filtersChanged ? "applyFilters" : !current ? "loading" : current.error ?? (page?.items.length ? "choosePatient" : unfiltered ? "emptyDirectory" : "empty"))}
      </p>
      {empty && <div className={styles.actions}>
        {unfiltered
          ? !registration && <button ref={emptyRegistrationButton} type="button" className="button-primary" disabled={recovery.locked} onClick={openRegistration}>{t("registerFirst")}</button>
          : <button type="button" className="button-secondary" disabled={recovery.locked} onClick={clearFilters}>{t("clearFilters")}</button>}
      </div>}
      {!filtersChanged && current?.error && <div><button className="button-secondary" disabled={recovery.locked} onClick={() => {
        if (recovery.isLocked()) return;
        resultsHeading.current?.focus();
        setQuery({ ...query });
      }}>{t("retry")}</button></div>}
      <div className={styles.actions}>
        <button type="button" className="button-secondary" aria-disabled={recovery.locked || filtersChanged || !current || trail.length === 1} onClick={() => {
          if (trail.length > 1) changePage(trail.slice(0, -1));
        }}>{t("previousPage")}</button>
        <button type="button" className="button-secondary" aria-disabled={recovery.locked || filtersChanged || !page?.next_cursor} onClick={() => {
          if (page?.next_cursor) changePage([...trail, page.next_cursor]);
        }}>{t("nextPage")}</button>
      </div>
      {!filtersChanged && !!page?.items.length && <ul className={styles.list}>{page.items.map(patient => <PatientChoice key={patient.id} patient={patient} onOpen={rememberSelection} />)}</ul>}
    </section>
  </div>;
}
