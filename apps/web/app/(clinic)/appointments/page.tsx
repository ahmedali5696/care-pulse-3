"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useProtectedSession } from "../../../components/clinic-shell";
import { BookingForm } from "../../../components/appointments/booking-form";
import { Calendar, SlotPicker, cairoToday, type CalendarFilters, type SlotSelection } from "../../../components/appointments/calendar";
import { PatientChooser } from "../../../components/appointments/patient-chooser";
import type { ReadPatient } from "../../../components/patients/patient-model";
import styles from "../../../components/appointments/appointments.module.css";

export default function AppointmentsPage() {
  const t = useTranslations("appointments");
  const { recovery, signal } = useProtectedSession();
  const [filters, setFilters] = useState<CalendarFilters>({ date: "", status: "", lane: "", patientId: "" });
  const [mounted, setMounted] = useState(false);
  const [booking, setBooking] = useState(false);
  const [patient, setPatient] = useState<ReadPatient | null>(null);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [refresh, setRefresh] = useState<{ generation: number; scope: AbortSignal }>({ generation: 0, scope: signal });
  const locked = recovery.locked;
  const bookingHeading = useRef<HTMLHeadingElement>(null);
  const bookingButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setFilters(previous => ({ ...previous, date: cairoToday() }));
    setMounted(true);
  }, []);
  useEffect(() => {
    if (booking) bookingHeading.current?.focus();
  }, [booking]);

  function refreshFacts(scope: AbortSignal) {
    if (scope.aborted || signal.aborted) return;
    setSelection(null);
    setRefresh(previous => ({ generation: previous.generation + 1, scope }));
  }
  function changeFilters(next: CalendarFilters) {
    if (recovery.isLocked()) return;
    setFilters(next);
    refreshFacts(signal);
  }
  function choosePatient(next: ReadPatient | null) {
    if (recovery.isLocked()) return;
    setPatient(next);
    setFilters(previous => ({ ...previous, patientId: "" }));
    refreshFacts(signal);
  }
  function closeBooking() {
    if (recovery.isLocked()) return;
    setBooking(false);
    choosePatient(null);
    requestAnimationFrame(() => { if (!signal.aborted && !recovery.isLocked()) bookingButton.current?.focus(); });
  }
  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      {mounted && !booking && <button type="button" ref={bookingButton} className="button-primary" disabled={locked} onClick={() => { if (!recovery.isLocked()) setBooking(true); }}>{t("newBooking")}</button>}
    </header>
    {mounted && <div className={styles.composition}>
      <Calendar filters={filters} onFilters={changeFilters} generation={refresh.generation} refreshScope={refresh.scope}
        patient={patient ? { id: patient.id, name: patient.name_parts.join(" ") } : null} locked={locked} />
      {booking && <section className={styles.panel} aria-labelledby="new-booking-title">
        <div className={styles.heading}><h2 id="new-booking-title" ref={bookingHeading} tabIndex={-1}>{t("newBooking")}</h2>
          <button type="button" disabled={locked} className="button-secondary" onClick={closeBooking}>{t("closeBooking")}</button></div>
        <PatientChooser patient={patient} locked={locked} onPatient={choosePatient} />
        {patient && <SlotPicker date={filters.date} generation={refresh.generation} refreshScope={refresh.scope} selection={selection} locked={locked}
          onSelect={next => { if (!recovery.isLocked()) setSelection(next); }} onRefresh={() => { if (!recovery.isLocked()) refreshFacts(signal); }} />}
        <BookingForm patient={patient} selection={selection} onRefresh={refreshFacts} onNextBooking={() => {
          choosePatient(null);
          bookingHeading.current?.focus();
        }} />
      </section>}
    </div>}
  </div>;
}
