"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { type ApiEnvelope } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import { PatientChoiceIdentity, patientListPath, patientListError, type PatientQuery, type PatientListError } from "../patients/patient-choice";
import type { ReadPatient, PatientPage } from "../patients/patient-model";
import styles from "./appointments.module.css";

type Props = { patient: ReadPatient | null; locked: boolean; onPatient: (patient: ReadPatient | null) => void };
type Listing = { query: PatientQuery; page?: PatientPage; error?: PatientListError };

export function PatientChooser({ patient, locked, onPatient }: Props) {
  const t = useTranslations("appointments");
  const registry = useTranslations("patientRegistry");
  const { signal, request, recovery } = useProtectedSession();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [query, setQuery] = useState<PatientQuery | null>(null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [priorCursors, setPriorCursors] = useState<(string | undefined)[]>([]);
  const selectedHeading = useRef<HTMLHeadingElement>(null);
  const nameField = useRef<HTMLInputElement>(null);
  const hadSelectedPatient = useRef(false);
  const changed = !!query && (name !== query.name || phone !== query.phone);
  const current = !changed && listing?.query === query ? listing : null;
  useEffect(() => {
    if (!query || patient || changed) return;
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    async function load() {
      try {
        const { data: page } = await request<ApiEnvelope<PatientPage>>(patientListPath(query!), { signal: requestSignal });
        requestSignal.throwIfAborted();
        setListing({ query: query!, page });
      } catch (error) {
        if (!controller.signal.aborted && !signal.aborted) setListing({ query: query!, error: patientListError(error) });
      }
    }
    void load();
    return () => controller.abort();
  }, [query, patient, changed, signal, request]);
  useEffect(() => {
    if (patient) { hadSelectedPatient.current = true; selectedHeading.current?.focus(); return; }
    if (!hadSelectedPatient.current) return;
    hadSelectedPatient.current = false;
    // Only claim focus when clearing the patient left it unowned; a caller may
    // have already focused its own panel (e.g. the new-booking heading).
    if (document.activeElement === document.body) nameField.current?.focus();
  }, [patient]);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (recovery.isLocked()) return;
    setPriorCursors([]);
    setQuery({ name, phone, archived: false });
  }
  function nextPage() {
    if (recovery.isLocked() || !query || !current?.page?.next_cursor) return;
    setPriorCursors(previous => [...previous, query.cursor]);
    setQuery({ ...query, cursor: current.page.next_cursor });
  }
  function previousPage() {
    if (recovery.isLocked() || !query || !current || !priorCursors.length) return;
    setQuery({ ...query, cursor: priorCursors[priorCursors.length - 1] });
    setPriorCursors(previous => previous.slice(0, -1));
  }
  const activePatients = current?.page?.items.filter(record => !record.archived) ?? [];
  const resultsStatus = !query ? t("patientPrompt") : changed ? registry("applyFilters") :
    !current ? registry("loading") : current.error ? registry(current.error) :
      activePatients.length ? t("patientPageResults", { count: activePatients.length }) : registry("empty");
  return <section className={styles.section} aria-labelledby="chooser-title">
    <h3 id="chooser-title" tabIndex={-1} ref={selectedHeading}>{t(patient ? "selectedPatient" : "choosePatient")}</h3>
    {patient ? <>
      <PatientChoiceIdentity patient={patient} />
      <button type="button" className="button-secondary" disabled={locked} onClick={() => {
        if (recovery.isLocked()) return;
        onPatient(null);
      }}>{t("changePatient")}</button>
    </> : <>
      <form className={styles.fields} method="post" onSubmit={search}>
        <label className={styles.field}><span>{registry("searchName")}</span><input ref={nameField} type="search" dir="auto" autoComplete="off" value={name} disabled={locked} onChange={event => setName(event.target.value)} /></label>
        <label className={styles.field}><span>{registry("searchPhone")}</span><input type="tel" dir="ltr" autoComplete="off" value={phone} disabled={locked} onChange={event => setPhone(event.target.value)} /></label>
        <div className={styles.actions}><button className="button-secondary" type="submit" disabled={locked}>{registry("search")}</button></div>
      </form>
      <p role="status" className={current?.error ? styles.error : styles.muted}>{resultsStatus}</p>
      {query && <div className={styles.actions}>
        <button className="button-secondary" disabled={locked} aria-disabled={changed || !current || !priorCursors.length}
          onClick={previousPage}>{t("previousPage")}</button>
        <button className="button-secondary" disabled={locked} aria-disabled={changed || !current?.page?.next_cursor}
          onClick={nextPage}>{t("nextPage")}</button>
        <button className="button-secondary" disabled={locked} aria-disabled={changed || !current?.error}
          onClick={() => { if (!recovery.isLocked() && current?.error) setQuery({ ...query }); }}>{registry("retry")}</button>
      </div>}
      {activePatients.length > 0 && <>
          <p className={styles.muted}>{registry("choosePatient")}</p>
          <ul className={styles.list}>
            {activePatients.map(record => <li className={styles.row} key={record.id}>
              <PatientChoiceIdentity patient={record} />
              <button className="button-secondary" disabled={locked} onClick={() => onPatient(record)}
                aria-label={t("selectNamed", { name: record.name_parts.join(" "), id: record.id })}>{t("selectPatient")}</button>
            </li>)}
          </ul>
        </>}
    </>}
  </section>;
}
