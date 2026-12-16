"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { formatCairoDate, parseQualifiedInstant } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import styles from "./appointments.module.css";

export type SlotSelection = {
  serviceDate: string; scheduleRevision: number; capacityRevision?: number;
  startsAt?: string; endsAt?: string;
};
type Candidate = { starts_at: string; ends_at: string; origin: "MANUAL" | "GENERATED"; available: boolean };
type Slots = {
  service_date: string; booking_mode: "OPEN" | "EXACT_TIME"; open_eligible: boolean;
  candidates: Candidate[]; schedule_revision: number; capacity_revision?: number;
};
const statuses = ["Booked", "Waiting", "In Examination", "Completed", "Cancelled", "No-show"] as const;
export type CalendarFilters = { date: string; status: string; lane: string; patientId: string };
type Appointment = {
  id: string; patient_id: string; patient_name: string; service_date: string; status: string; service_type: string;
  lane: string; booking_mode: string; starts_at: string | null; ends_at: string | null; number: number;
};
type AppointmentPage = { items: Appointment[]; next_cursor: string | null };
type ReadState<T> = { key: string; data: T } | { key: string; error: "unavailable" | "denied" | "throttled" };

export function cairoToday() {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", calendar: "gregory",
    numberingSystem: "latn", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const part = (type: string) => parts.find(entry => entry.type === type)?.value;
  return [part("year"), part("month"), part("day")].join("-");
}

function readError(error: unknown) {
  if (error instanceof ApiError && [401, 403, 404].includes(error.status)) return "denied" as const;
  if (error instanceof ApiError && error.status === 429) return "throttled" as const;
  return "unavailable" as const;
}

function cairoTime(instant: string, locale: string) {
  return new Intl.DateTimeFormat(locale, { timeZone: "Africa/Cairo", hour: "2-digit",
    minute: "2-digit", timeZoneName: "shortOffset" }).format(parseQualifiedInstant(instant));
}

export function formatSlotInterval(starts: string, ends: string, locale: string) {
  return cairoTime(starts, locale) + " – " + cairoTime(ends, locale);
}

function hasValidPatientNames(page: AppointmentPage) {
  return !!page && Array.isArray(page.items) && page.items.every(appointment =>
    appointment && typeof appointment.patient_name === "string" && appointment.patient_name.trim().length > 0);
}

export function formatCalendarDay(date: string, locale: string) {
  return new Intl.DateTimeFormat(locale, { dateStyle: "long", timeZone: "Africa/Cairo", calendar: "gregory" })
    .format(parseQualifiedInstant(`${date}T12:00:00Z`));
}

function useCalendarRead<T>(path: string | null, generation: number | string, refreshScope: AbortSignal) {
  const { signal, request } = useProtectedSession();
  const key = JSON.stringify([path, generation]);
  const [state, setState] = useState<ReadState<T> | null>(null);
  useEffect(() => {
    if (!path || refreshScope.aborted || signal.aborted) return;
    const controller = new AbortController();
    const requestSignal = AbortSignal.any([signal, refreshScope, controller.signal, AbortSignal.timeout(15_000)]);
    async function load() {
      try {
        const response = await request<ApiEnvelope<T>>(path!, { signal: requestSignal });
        requestSignal.throwIfAborted();
        setState({ key, data: response.data });
      } catch (error) {
        if (!signal.aborted && !refreshScope.aborted && !controller.signal.aborted) setState({ key, error: readError(error) });
      }
    }
    void load();
    return () => controller.abort();
  }, [path, key, signal, request, refreshScope]);
  return state?.key === key ? state : null;
}

type CalendarProps = {
  filters: CalendarFilters; onFilters: (filters: CalendarFilters) => void;
  onRefresh: () => void;
  patient: { id: string; name: string } | null; locked: boolean; generation: number; refreshScope: AbortSignal;
  onSelectAppointment?: (appointmentId: string) => void;
};

export function Calendar({ filters, onFilters, onRefresh, patient, locked, generation, refreshScope, onSelectAppointment }: CalendarProps) {
  const { recovery } = useProtectedSession();
  const t = useTranslations("appointments");
  const history = useTranslations("patientHistory");
  const locale = useLocale();
  const [pagination, setPagination] = useState<{ scope: string; cursors: string[] } | null>(null);
  const scope = JSON.stringify([filters, generation]);
  const cursors = pagination?.scope === scope ? pagination.cursors : [];
  const query = new URLSearchParams({ service_date: filters.date, limit: "25" });
  if (filters.status) query.set("status", filters.status);
  if (filters.lane) query.set("lane", filters.lane);
  if (filters.patientId) query.set("patient_id", filters.patientId);
  if (cursors.length) query.set("cursor", cursors[cursors.length - 1]!);
  const listing = useCalendarRead<AppointmentPage>(filters.date ? "/api/appointments?" + query : null, generation, refreshScope);
  const page = listing && "data" in listing && hasValidPatientNames(listing.data) ? listing.data : null;
  const error = listing && ("error" in listing ? listing.error : !page ? "unavailable" : null);
  const status = !filters.date ? t("chooseDate") : !listing ? t("loading") : error ? t(error) :
    page?.items.length ? t("pageResults", { count: page.items.length }) : t("empty");
  function change(next: Partial<CalendarFilters>) {
    if (recovery.isLocked()) return;
    setPagination(null);
    onFilters({ ...filters, ...next });
  }
  function pageTo(next: string[]) {
    if (!recovery.isLocked() && listing) setPagination({ scope, cursors: next });
  }
  return <section className={styles.panel} aria-labelledby="calendar-title">
    <h2 id="calendar-title">{t("daily")}</h2>
    <div className={styles.fields}>
      <div className={styles.field}>
        <label className={styles.field}><span>{t("date")}</span><input type="date" dir="ltr" required
          aria-describedby={filters.date ? "calendar-cairo-day" : undefined}
          disabled={locked} value={filters.date} onChange={event => {
            const value = event.currentTarget.value;
            change({ date: /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "" });
          }} /></label>
        {filters.date && <p id="calendar-cairo-day" className={styles.muted}>{t("cairoDay", { date: formatCalendarDay(filters.date, locale) })}</p>}
      </div>
      <label className={styles.field}><span>{history("status")}</span><select disabled={locked}
        value={filters.status} onChange={event => change({ status: event.target.value })}>
        <option value="">{t("allStatuses")}</option>
        {statuses.map(status => <option key={status} value={status}>{history("values." + status)}</option>)}
      </select></label>
      <label className={styles.field}><span>{history("lane")}</span><select disabled={locked}
        value={filters.lane} onChange={event => change({ lane: event.target.value })}>
        <option value="">{t("allLanes")}</option><option value="MAIN">{history("values.MAIN")}</option>
        <option value="EMERGENCY">{history("values.EMERGENCY")}</option>
      </select></label>
    </div>
    {patient && <label><input type="checkbox" disabled={locked} checked={filters.patientId === patient.id}
      onChange={event => change({ patientId: event.target.checked ? patient.id : "" })} /> {t("onlyPatient", { name: "\u2068" + patient.name + "\u2069" })}</label>}
    <div className={`${styles.heading} ${styles.calendarRefresh}`}>
      <button className="button-secondary" disabled={locked} onClick={() => { if (recovery.isLocked()) return; setPagination(null); onRefresh(); }}>{t("refresh")}</button>
    </div>
    <p role="status" className={error ? styles.error : styles.muted}>{status}</p>
    <div className={styles.actions}>
      <button className="button-secondary" disabled={locked} aria-disabled={!listing || !cursors.length}
        onClick={() => { if (cursors.length) pageTo(cursors.slice(0, -1)); }}>{t("previousPage")}</button>
      <button className="button-secondary" disabled={locked} aria-disabled={!page?.next_cursor}
        onClick={() => { if (page?.next_cursor) pageTo([...cursors, page.next_cursor]); }}>{t("nextPage")}</button>
    </div>
    {page && page.items.length > 0 && <ul className={styles.list}>
      {page.items.map(appointment => <AppointmentRow key={appointment.id} appointment={appointment}
        onSelectAppointment={onSelectAppointment} locked={locked} />)}
    </ul>}
  </section>;
}

function AppointmentRow({ appointment, onSelectAppointment, locked }: {
  appointment: Appointment; onSelectAppointment?: (appointmentId: string) => void; locked: boolean;
}) {
  const { recovery } = useProtectedSession();
  const t = useTranslations("appointments");
  const h = useTranslations("patientHistory");
  const locale = useLocale();
  const label = (code: string) => h.has("values." + code) ? h("values." + code) : h("unknownValue");
  return <li className={styles.row}>
    <div className={styles.identity}>
      <h3 className={styles.calendarPatientName}><bdi>{appointment.patient_name}</bdi></h3>
      <span className={styles.calendarPatientId}>{t("patientId")}: <bdi dir="ltr">{appointment.patient_id}</bdi></span>
      <strong>{h("number")} <bdi>{appointment.number}</bdi> · {label(appointment.status)}</strong>
      <span>{label(appointment.service_type)} · {label(appointment.lane)}</span>
      <span>{appointment.starts_at && appointment.ends_at ? <bdi>{formatSlotInterval(appointment.starts_at, appointment.ends_at, locale)}</bdi> : t("openDay")}</span>
    </div>
    <Link href={"/patients/" + appointment.patient_id} prefetch={false} aria-disabled={recovery.locked}
      aria-label={t("openNamed", { name: appointment.patient_name, id: appointment.patient_id })}
      onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }}>{t("openPatient")}</Link>
    {onSelectAppointment && (appointment.status === "Booked" || appointment.status === "Waiting") &&
      <button type="button" className="button-secondary" disabled={locked || recovery.locked}
        data-change-appointment-id={appointment.id}
        aria-label={t("changeNamed", { name: appointment.patient_name, number: appointment.number })}
        onClick={() => { if (!recovery.isLocked()) onSelectAppointment(appointment.id); }}>
        {t("changeAppointment")}</button>}
  </li>;
}

type SlotProps = { date: string; generation: number; refreshScope: AbortSignal; selection: SlotSelection | null;
  locked: boolean; onSelect: (selection: SlotSelection | null) => void; onRefresh: () => void };

export function SlotPicker({ date, generation, refreshScope, selection, locked, onSelect, onRefresh }: SlotProps) {
  const t = useTranslations("appointments");
  const h = useTranslations("patientHistory");
  const locale = useLocale();
  const slots = useCalendarRead<Slots>(date ? "/api/slots?" + new URLSearchParams({ service_date: date }) : null, generation, refreshScope);
  const facts = slots && "data" in slots && slots.data.service_date === date ? slots.data : null;
  const error = slots && ("error" in slots ? slots.error : !facts ? "unavailable" : null);
  const status = !date ? t("chooseDate") : !slots ? t("loadingSlots") : error ? t(error) :
    facts && (facts.booking_mode === "OPEN" ? !facts.open_eligible : !facts.candidates.some(candidate => candidate.available)) ?
      t("noSlots") : t("chooseAvailableSlot");
  function choose(candidate?: Candidate) {
    if (!facts || locked) return;
    onSelect({ serviceDate: facts.service_date, scheduleRevision: facts.schedule_revision,
      ...(facts.capacity_revision !== undefined ? { capacityRevision: facts.capacity_revision } : {}),
      ...(candidate ? { startsAt: candidate.starts_at, endsAt: candidate.ends_at } : {}) });
  }
  return <section className={styles.section} aria-labelledby="slot-title">
    <div className={styles.heading}><h3 id="slot-title">{t("slot")}</h3>
      <button type="button" className="button-secondary" disabled={locked || !date} onClick={onRefresh}>{t("refreshSlots")}</button></div>
    {date && <p className={styles.muted}>{formatCairoDate(date, locale)} · {t("cairoTime")}</p>}
    <p role="status" className={error ? styles.error : styles.muted}>{status}</p>
    {facts && <>
        <p>{h("bookingMode")}: <strong>{h("values." + facts.booking_mode)}</strong></p>
        {facts.booking_mode === "OPEN" ? facts.open_eligible ? <label className={styles.slot}>
          <input type="radio" name="booking-slot" disabled={locked} checked={!!selection && !selection.startsAt} onChange={() => choose()} />
          <span>{t("openDay")}</span>
        </label> : null : facts.candidates.length ? <fieldset className={styles.slotList}>
          <legend>{t("chooseSlot")}</legend>
          {facts.candidates.map(candidate => <label className={styles.slot} key={candidate.starts_at + candidate.ends_at}>
            <input type="radio" name="booking-slot" disabled={locked || !candidate.available}
              checked={selection?.startsAt === candidate.starts_at && selection?.endsAt === candidate.ends_at}
              onChange={() => choose(candidate)} />
            <span><bdi>{formatSlotInterval(candidate.starts_at, candidate.ends_at, locale)}</bdi><small>{t(candidate.origin === "MANUAL" ? "manual" : "generated")} · {t(candidate.available ? "available" : "notAvailable")}</small></span>
          </label>)}
        </fieldset> : null}
      </>}
  </section>;
}
