"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { BookingForm } from "../../../components/appointments/booking-form";
import { Calendar, SlotPicker, cairoToday, type CalendarFilters, type SlotSelection } from "../../../components/appointments/calendar";
import { PatientChooser } from "../../../components/appointments/patient-chooser";
import type { ReadPatient } from "../../../components/patients/patient-model";
import styles from "../../../components/appointments/appointments.module.css";

export default function AppointmentsPage() {
  const t = useTranslations("appointments");
  const [filters, setFilters] = useState<CalendarFilters>({ date: "", status: "", lane: "", patientId: "" });
  const [mounted, setMounted] = useState(false);
  const [booking, setBooking] = useState(false);
  const [patient, setPatient] = useState<ReadPatient | null>(null);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [generation, setGeneration] = useState(0);
  const [locked, setLocked] = useState(false);
  const bookingHeading = useRef<HTMLHeadingElement>(null);
  const bookingButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setFilters(previous => ({ ...previous, date: cairoToday() }));
    setMounted(true);
  }, []);
  useEffect(() => {
    if (booking) bookingHeading.current?.focus();
  }, [booking]);

  function refreshFacts() {
    setSelection(null);
    setGeneration(previous => previous + 1);
  }
  function changeFilters(next: CalendarFilters) {
    setFilters(next);
    refreshFacts();
  }
  function choosePatient(next: ReadPatient | null) {
    setPatient(next);
    setFilters(previous => ({ ...previous, patientId: "" }));
    refreshFacts();
  }
  function closeBooking() {
    setBooking(false);
    choosePatient(null);
    requestAnimationFrame(() => bookingButton.current?.focus());
  }
  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      {mounted && !booking && <button type="button" ref={bookingButton} className="button-primary" onClick={() => setBooking(true)}>{t("newBooking")}</button>}
    </header>
    {mounted && <div className={styles.composition}>
      <Calendar filters={filters} onFilters={changeFilters} generation={generation}
        patient={patient ? { id: patient.id, name: patient.name_parts.join(" ") } : null} locked={locked} />
      {booking && <section className={styles.panel} aria-labelledby="new-booking-title">
        <div className={styles.heading}><h2 id="new-booking-title" ref={bookingHeading} tabIndex={-1}>{t("newBooking")}</h2>
          <button type="button" disabled={locked} className="button-secondary" onClick={closeBooking}>{t("closeBooking")}</button></div>
        <PatientChooser patient={patient} locked={locked} onPatient={choosePatient} />
        {patient && <SlotPicker date={filters.date} generation={generation} selection={selection} locked={locked}
          onSelect={setSelection} onRefresh={refreshFacts} />}
        <BookingForm patient={patient} selection={selection} onBooked={refreshFacts}
          onRefresh={refreshFacts} onLockedChange={setLocked} />
      </section>}
    </div>}
  </div>;
}
