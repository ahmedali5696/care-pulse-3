"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useProtectedSession } from "../../../components/clinic-shell";
import { BookingForm } from "../../../components/appointments/booking-form";
import { Calendar, SlotPicker, cairoToday, type CalendarFilters, type SlotSelection } from "../../../components/appointments/calendar";
import { PatientChooser } from "../../../components/appointments/patient-chooser";
import { IndividualChange } from "../../../components/appointments/individual-change";
import type { ReadPatient } from "../../../components/patients/patient-model";
import styles from "../../../components/appointments/appointments.module.css";

function focusBooking(heading: HTMLHeadingElement | null) {
  if (!heading) return;
  heading.focus({ preventScroll: true });
  const bounds = heading.getBoundingClientRect();
  heading.scrollIntoView({ block: bounds.top < 0 || bounds.bottom > window.innerHeight ? "start" : "nearest" });
}

export default function AppointmentsPage() {
  const t = useTranslations("appointments");
  const { recovery, signal } = useProtectedSession();
  const [filters, setFilters] = useState<CalendarFilters>({ date: "", status: "", lane: "", patientId: "" });
  const [mounted, setMounted] = useState(false);
  const [booking, setBooking] = useState(false);
  const [patient, setPatient] = useState<ReadPatient | null>(null);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [selectedAppointmentId, setSelectedAppointmentId] = useState<string | null>(null);
  const [refresh, setRefresh] = useState<{ generation: number; scope: AbortSignal }>({ generation: 0, scope: signal });
  const locked = recovery.locked;
  const appointmentsHeading = useRef<HTMLHeadingElement>(null);
  const bookingHeading = useRef<HTMLHeadingElement>(null);
  const bookingButton = useRef<HTMLButtonElement>(null);
  const composition = useRef<HTMLDivElement>(null);
  const changeFocusFrame = useRef(0);

  useEffect(() => {
    setFilters(previous => ({ ...previous, date: cairoToday() }));
    setMounted(true);
    return () => cancelAnimationFrame(changeFocusFrame.current);
  }, []);
  useEffect(() => {
    if (!booking) return;
    const heading = bookingHeading.current;
    const layout = composition.current;
    if (!heading || !layout) return;
    focusBooking(heading);
    // A pending calendar read can insert rows above the focused booking panel.
    const observer = new ResizeObserver(() => {
      if (document.activeElement !== heading) return;
      const { top, bottom } = heading.getBoundingClientRect();
      if (top < 0 || bottom > window.innerHeight) heading.scrollIntoView({ block: "nearest" });
    });
    observer.observe(layout);
    return () => observer.disconnect();
  }, [booking]);

  function refreshFacts(scope: AbortSignal) {
    if (scope.aborted || signal.aborted) return;
    setSelection(null);
    setRefresh(previous => ({ generation: previous.generation + 1, scope }));
  }
  function changeFilters(next: CalendarFilters) {
    if (recovery.isLocked()) return;
    setFilters(next);
    if (next.date !== filters.date) refreshFacts(signal);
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
  function closeChange() {
    const appointmentId = selectedAppointmentId;
    if (!appointmentId || signal.aborted || recovery.isLocked()) return;
    const previousFocus = document.activeElement;
    setSelectedAppointmentId(null);
    cancelAnimationFrame(changeFocusFrame.current);
    changeFocusFrame.current = requestAnimationFrame(() => {
      if (signal.aborted || recovery.isLocked()) return;
      if (document.activeElement !== document.body && document.activeElement !== previousFocus) return;
      const opener = composition.current?.querySelector<HTMLButtonElement>(
        `button[data-change-appointment-id="${CSS.escape(appointmentId)}"]:enabled`);
      opener?.focus();
      if (!opener || document.activeElement !== opener) appointmentsHeading.current?.focus();
    });
  }
  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1 ref={appointmentsHeading} tabIndex={-1}>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      {mounted && <button type="button" ref={bookingButton} className={booking ? "button-secondary" : "button-primary"} disabled={locked}
        aria-controls={booking ? "booking-panel" : undefined} onClick={() => {
          if (recovery.isLocked()) return;
          if (booking) focusBooking(bookingHeading.current);
          else setBooking(true);
        }}>{t(booking ? "returnToBooking" : "newBooking")}</button>}
    </header>
    {mounted && <div ref={composition} className={styles.composition}>
      <Calendar filters={filters} onFilters={changeFilters} generation={refresh.generation} refreshScope={refresh.scope}
        onRefresh={() => { if (!recovery.isLocked()) refreshFacts(signal); }}
        onSelectAppointment={next => {
          if (recovery.isLocked()) return;
          cancelAnimationFrame(changeFocusFrame.current);
          setSelectedAppointmentId(next);
        }}
        patient={patient ? { id: patient.id, name: patient.name_parts.join(" ") } : null} locked={locked} />
      {booking && <section id="booking-panel" className={styles.panel} aria-labelledby="new-booking-title">
        <div className={styles.heading}><h2 id="new-booking-title" ref={bookingHeading} tabIndex={-1}>{t("newBooking")}</h2>
          <button type="button" disabled={locked} className="button-secondary" onClick={closeBooking}>{t("closeBooking")}</button></div>
        <button type="button" disabled={locked} className={`button-secondary ${styles.backToAppointments}`}
          onClick={() => { if (!recovery.isLocked()) appointmentsHeading.current?.focus(); }}>{t("backToAppointments")}</button>
        <PatientChooser patient={patient} locked={locked} onPatient={choosePatient} />
        {patient && <SlotPicker date={filters.date} generation={refresh.generation} refreshScope={refresh.scope} selection={selection} locked={locked}
          onSelect={next => { if (!recovery.isLocked()) setSelection(next); }} onRefresh={() => { if (!recovery.isLocked()) refreshFacts(signal); }} />}
        <BookingForm patient={patient} selection={selection} onRefresh={refreshFacts} onNextBooking={() => {
          choosePatient(null);
          focusBooking(bookingHeading.current);
        }} />
      </section>}
    </div>}
    {mounted && selectedAppointmentId && <IndividualChange appointmentId={selectedAppointmentId}
      onClose={closeChange}
      onRefreshFacts={refreshFacts} />}
  </div>;
}
