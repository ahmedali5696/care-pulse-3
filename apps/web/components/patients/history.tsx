"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, type apiRequest, type ApiEnvelope } from "../../lib/api";
import { formatCairoDate, formatCairoInstant, parseQualifiedInstant } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import { rememberVisitHandoff } from "../visits/visit-handoff";
import { canonicalDate } from "../visits/visit-model";
import styles from "./patients.module.css";

type Appointment = {
  id: string; patient_id: string; doctor_staff_id: string; service_date: string;
  status: string; service_type: string; classification: string; lane: string; booking_mode: string;
  starts_at: string | null; ends_at: string | null; number: number; revision: number;
};
type HistoryEntry = {
  action: string; old_status: string | null; new_status: string;
  old_service_date: string | null; new_service_date: string;
  old_number: number | null; new_number: number; appointment_revision: number; reason?: null;
};
type AppointmentDetail = Appointment & {
  history: HistoryEntry[];
  decision_control?: { source_visit_id: string } | null;
  followup_control?: {
    source_visit_id: string; claim_id: string; approved_deadline?: string | null;
    extension_evidence?: { approved_deadline: string } | null;
  } | null;
};
type AppointmentPage = { items: Appointment[]; next_cursor: string | null };
type VisitReference = { visit_id: string; appointment_id: string; patient_id: string; doctor_staff_id: string; service_date: string };
type VisitState = { phase: "loading" | "unavailable" | "absent" } | { phase: "verified"; id: string };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function useHistoryLabels() {
  const t = useTranslations("patientHistory");
  const locale = useLocale();
  const label = (code: string) => t.has(`values.${code}`) ? t(`values.${code}`) : t("unknownValue");
  const date = (day: string | null) => day ? formatCairoDate(day, locale) : t("notApplicable");
  return { t, locale, label, date };
}

function AppointmentFacts({ appointment }: { appointment: Appointment }) {
  const { t, locale, label, date } = useHistoryLabels();
  return <dl className={styles.details}>
    <div><dt>{t("date")}</dt><dd>{date(appointment.service_date)}</dd></div>
    <div><dt>{t("number")}</dt><dd className={styles.numeric}>{appointment.number}</dd></div>
    <div><dt>{t("status")}</dt><dd>{label(appointment.status)}</dd></div>
    <div><dt>{t("service")}</dt><dd>{label(appointment.service_type)}</dd></div>
    <div><dt>{t("classification")}</dt><dd>{label(appointment.classification)}</dd></div>
    <div><dt>{t("lane")}</dt><dd>{label(appointment.lane)}</dd></div>
    <div><dt>{t("bookingMode")}</dt><dd>{label(appointment.booking_mode)}</dd></div>
    {appointment.starts_at && appointment.ends_at && <>
      <div><dt>{t("starts")}</dt><dd>{formatCairoInstant(appointment.starts_at, locale)}</dd></div>
      <div><dt>{t("ends")}</dt><dd>{formatCairoInstant(appointment.ends_at, locale)}</dd></div>
    </>}
    <div><dt>{t("revision")}</dt><dd className={styles.numeric}>{appointment.revision}</dd></div>
    <div className={styles.full}><dt>{t("appointmentId")}</dt><dd className={styles.numeric}><bdi dir="ltr">{appointment.id}</bdi></dd></div>
    <div className={styles.full}><dt>{t("doctorId")}</dt><dd className={styles.numeric}><bdi dir="ltr">{appointment.doctor_staff_id}</bdi></dd></div>
  </dl>;
}

function HistoryEntries({ entries }: { entries: HistoryEntry[] }) {
  const { t, label, date } = useHistoryLabels();
  return <div className={styles.history}>
    <h3>{t("changes")}</h3>
    {entries.length === 0 ? <p className={styles.muted}>{t("emptyChanges")}</p> : <ol className={styles.list}>
      {entries.map(entry => <li className={styles.row} key={entry.appointment_revision}>
        <div className={styles.identity}>
          <strong>{label(entry.action)} Â· {t("revision")} {entry.appointment_revision}</strong>
          <span>{t("previous")}: {entry.old_status === null ? t("notApplicable") : `${label(entry.old_status)} Â· ${date(entry.old_service_date)} Â· ${t("number")} ${entry.old_number}`}</span>
          <span>{t("current")}: {label(entry.new_status)} Â· {date(entry.new_service_date)} Â· {t("number")} {entry.new_number}</span>
        </div>
      </li>)}
    </ol>}
  </div>;
}

async function verifyOwnVisit(detail: AppointmentDetail, request: typeof apiRequest, signal: AbortSignal): Promise<VisitState> {
  const visitId = detail.decision_control?.source_visit_id;
  if (!visitId) {
    const hadVisit = detail.status === "Completed" || detail.status === "In Examination" ||
      detail.history.some(entry => entry.old_status === "In Examination" || entry.new_status === "In Examination");
    return { phase: hadVisit ? "unavailable" : "absent" };
  }
  if (!UUID.test(visitId)) return { phase: "unavailable" };
  const { data: visit } = await request<ApiEnvelope<VisitReference>>(`/api/visits/${visitId}`, { signal });
  if (visit.visit_id !== visitId || visit.appointment_id !== detail.id || visit.patient_id !== detail.patient_id || visit.doctor_staff_id !== detail.doctor_staff_id || visit.service_date !== detail.service_date) {
    return { phase: "unavailable" };
  }
  return { phase: "verified", id: visitId };
}

async function verifyConfirmedSource(detail: AppointmentDetail, request: typeof apiRequest, signal: AbortSignal): Promise<VisitState> {
  const visitId = detail.followup_control?.source_visit_id;
  if (!visitId) return { phase: "absent" };
  const claimId = detail.followup_control?.claim_id;
  if (!UUID.test(visitId) || !claimId || !UUID.test(claimId)) return { phase: "unavailable" };
  const { data: visit } = await request<ApiEnvelope<VisitReference>>(`/api/visits/${visitId}`, { signal });
  if (visit.visit_id !== visitId || visit.patient_id !== detail.patient_id ||
      visit.doctor_staff_id !== detail.doctor_staff_id) {
    return { phase: "unavailable" };
  }
  return { phase: "verified", id: visitId };
}

function AppointmentDetails({ appointmentId, patientId, patientName, onClose }: {
  appointmentId: string; patientId: string; patientName?: string; onClose: () => void;
}) {
  const t = useTranslations("patientHistory");
  const { session, signal: sessionSignal, request: protectedRequest, recovery } = useProtectedSession();
  const request = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [detail, setDetail] = useState<AppointmentDetail | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "unavailable">("loading");
  const [visit, setVisit] = useState<VisitState>({ phase: "loading" });
  const [sourceVisit, setSourceVisit] = useState<VisitState>({ phase: "loading" });
  const [authoritativeCairoDate, setAuthoritativeCairoDate] = useState<string | null>(null);

  const reopen = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any([controller.signal, sessionSignal, AbortSignal.timeout(15_000)]);
    setDetail(null);
    setAuthoritativeCairoDate(null);
    setPhase("loading");
    setVisit({ phase: "loading" });
    setSourceVisit({ phase: "loading" });
    try {
      const { data: fresh } = await protectedRequest<ApiEnvelope<AppointmentDetail>>(`/api/appointments/${appointmentId}`, { signal });
      if (fresh.id !== appointmentId || fresh.patient_id !== patientId) throw new ApiError(404, "UNAVAILABLE");
      if (fresh.starts_at !== null) parseQualifiedInstant(fresh.starts_at);
      if (fresh.ends_at !== null) parseQualifiedInstant(fresh.ends_at);
      signal.throwIfAborted();
      setDetail(fresh);
      if (fresh.status === "In Examination") {
        try {
          const day = await protectedRequest<ApiEnvelope<{ current_service_date?: unknown }>>(
            `/api/reconciliation?date=${fresh.service_date}&limit=1`, { signal });
          if (canonicalDate(day.data.current_service_date)) {
            signal.throwIfAborted();
            setAuthoritativeCairoDate(day.data.current_service_date);
          }
        } catch { if (!signal.aborted && !sessionSignal.aborted) setAuthoritativeCairoDate(null); }
      }
      signal.throwIfAborted();
      setPhase("ready");
      try {
        const verified = await verifyOwnVisit(fresh, protectedRequest, signal);
        signal.throwIfAborted();
        setVisit(verified);
      } catch { if (!controller.signal.aborted && !sessionSignal.aborted) setVisit({ phase: "unavailable" }); }
      try {
        const verifiedSource = await verifyConfirmedSource(fresh, protectedRequest, signal);
        signal.throwIfAborted();
        setSourceVisit(verifiedSource);
      } catch { if (!controller.signal.aborted && !sessionSignal.aborted) setSourceVisit({ phase: "unavailable" }); }
    } catch { if (!controller.signal.aborted && !sessionSignal.aborted) setPhase("unavailable"); }
  }, [appointmentId, patientId, sessionSignal, protectedRequest]);

  useEffect(() => {
    void reopen();
    return () => request.current?.abort();
  }, [reopen]);
  useEffect(() => { heading.current?.focus(); }, []);

  return <section className={styles.section} id="selected-appointment-details" aria-labelledby="selected-appointment-title">
    <div className={styles.heading}>
      <h3 id="selected-appointment-title" tabIndex={-1} ref={heading}>{t("appointmentDetail")}</h3>
      <div className={styles.actions}>
        <button type="button" className="button-secondary" aria-disabled={phase === "loading"} onClick={() => { if (phase !== "loading") void reopen(); }}>{t("refreshDetail")}</button>
        <button type="button" className="button-secondary" onClick={onClose}>{t("closeDetail")}</button>
      </div>
    </div>
    <p role="status" className={phase === "loading" ? styles.status : phase === "unavailable" ? styles.error : styles.quietStatus}>
      {phase === "loading" ? t("loading") : phase === "unavailable" ? t("detailUnavailable") : t("detailReady")}
    </p>
    {detail && <AppointmentFacts appointment={detail} />}
    <p role="status" className={!detail ? styles.quietStatus : visit.phase === "verified" ? styles.status : visit.phase === "unavailable" ? styles.error : styles.muted}>
      {detail && (visit.phase === "verified" ? <>{t("verifiedVisit")}: <bdi dir="ltr" className={styles.numeric}>{visit.id}</bdi></>
        : t(visit.phase === "loading" ? "checkingVisit" : visit.phase === "unavailable" ? "visitUnavailable" : "noVisit"))}
    </p>
    {detail && visit.phase === "verified" && <div className={styles.actions}>
      <Link href={`/visits/${visit.id}`} prefetch={false} className="button-primary"
        aria-disabled={recovery.locked}
        onNavigate={event => {
          if (recovery.isLocked()) { event.preventDefault(); return; }
          rememberVisitHandoff({
            sessionMarker: session.session_marker, visitId: visit.id,
            appointmentId: detail.id, patientId: detail.patient_id,
            doctorStaffId: detail.doctor_staff_id, serviceDate: detail.service_date,
            patientName, bookingNumber: detail.number, lane: detail.lane,
            authoritativeCairoDate: authoritativeCairoDate ?? undefined,
          });
        }}>{t("openVisit")}</Link>
    </div>}
    {detail && sourceVisit.phase === "verified" && <div className={styles.actions}>
      <Link href={`/visits/${sourceVisit.id}`} prefetch={false} className="button-secondary"
        aria-disabled={recovery.locked}
        onNavigate={event => {
          if (recovery.isLocked()) { event.preventDefault(); return; }
          rememberVisitHandoff({
            sessionMarker: session.session_marker, visitId: sourceVisit.id,
            patientId: detail.patient_id, doctorStaffId: detail.doctor_staff_id,
            patientName, confirmedAppointmentId: detail.id,
            confirmedClaimId: detail.followup_control?.claim_id,
            confirmedApprovedDeadline: detail.followup_control?.extension_evidence?.approved_deadline ??
              detail.followup_control?.approved_deadline ?? undefined,
            authoritativeCairoDate: authoritativeCairoDate ?? undefined,
          });
        }}>{t("openConfirmedSource")}</Link>
    </div>}
    {detail && <HistoryEntries entries={detail.history} />}
  </section>;
}

export function PatientHistory({ patientId, patientName }: { patientId: string; patientName?: string }) {
  const { t, date, label } = useHistoryLabels();
  const { signal: sessionSignal, request: protectedRequest } = useProtectedSession();
  const request = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const origin = useRef<HTMLButtonElement | null>(null);
  const [trail, setTrail] = useState<(string | null)[]>([null]);
  const [listing, setListing] = useState<AppointmentPage | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "unavailable">("loading");
  const [selected, setSelected] = useState<{ id: string; opening: number } | null>(null);

  const loadPage = useCallback(async (cursors: (string | null)[]) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any([controller.signal, sessionSignal, AbortSignal.timeout(15_000)]);
    setTrail(cursors);
    setPhase("loading");
    setListing(null);
    setSelected(null);
    const query = new URLSearchParams({ patient_id: patientId, limit: "25" });
    const cursor = cursors.at(-1);
    if (cursor) query.set("cursor", cursor);
    try {
      const { data: page } = await protectedRequest<ApiEnvelope<AppointmentPage>>(`/api/appointments?${query}`, { signal });
      if (page.items.some(appointment => appointment.patient_id !== patientId || !UUID.test(appointment.id))) throw new ApiError(503, "UNAVAILABLE");
      signal.throwIfAborted();
      setListing(page);
      setPhase("ready");
    } catch { if (!controller.signal.aborted && !sessionSignal.aborted) setPhase("unavailable"); }
  }, [patientId, sessionSignal, protectedRequest]);

  useEffect(() => {
    void loadPage([null]);
    return () => request.current?.abort();
  }, [loadPage]);

  return <section className={styles.panel} aria-labelledby="patient-history-title">
    <div className={styles.heading}>
      <h2 id="patient-history-title" ref={heading} tabIndex={-1}>{t("title")}</h2>
      <button type="button" className="button-secondary" aria-disabled={phase === "loading"} onClick={() => { if (phase !== "loading") void loadPage([null]); }}>{t("refreshList")}</button>
    </div>
    <p className={styles.muted}>{t("description")}</p>
    <p role="status" className={phase === "loading" ? styles.status : phase === "unavailable" ? styles.error : styles.muted}>
      {t(phase === "loading" ? "loading" : phase === "unavailable" ? "listUnavailable" : listing?.items.length ? "populated" : "empty")}
    </p>
    {phase === "unavailable" && <div><button type="button" className="button-secondary" onClick={() => { heading.current?.focus(); void loadPage(trail); }}>{t("retry")}</button></div>}
    <div className={styles.actions}>
      <button type="button" className="button-secondary" aria-disabled={phase === "loading" || trail.length === 1} onClick={() => { if (phase !== "loading" && trail.length > 1) void loadPage(trail.slice(0, -1)); }}>{t("previousPage")}</button>
      <button type="button" className="button-secondary" aria-disabled={!listing?.next_cursor} onClick={() => { if (listing?.next_cursor) void loadPage([...trail, listing.next_cursor]); }}>{t("nextPage")}</button>
    </div>
    {!!listing?.items.length && <ul className={styles.list}>
        {listing.items.map(appointment => <li key={appointment.id} className={styles.row}>
          <div className={styles.identity}>
            <strong>{date(appointment.service_date)} Â· {t("number")} {appointment.number}</strong>
            <span>{label(appointment.status)} Â· {label(appointment.service_type)} Â· {label(appointment.classification)}</span>
            <bdi dir="ltr" className={`${styles.numeric} ${styles.muted}`}>{appointment.id}</bdi>
          </div>
          <button type="button" className="button-secondary" aria-expanded={selected?.id === appointment.id}
            aria-controls={selected?.id === appointment.id ? "selected-appointment-details" : undefined}
            aria-label={t("openNamed", { date: date(appointment.service_date), number: appointment.number, id: appointment.id })}
            onClick={event => {
              origin.current = event.currentTarget;
              setSelected(previous => ({ id: appointment.id, opening: (previous?.opening ?? 0) + 1 }));
            }}>{t("openDetail")}</button>
        </li>)}
      </ul>}
    {selected && <AppointmentDetails key={`${selected.id}:${selected.opening}`} appointmentId={selected.id} patientId={patientId} patientName={patientName} onClose={() => {
      origin.current?.focus();
      setSelected(null);
    }} />}
  </section>;
}
