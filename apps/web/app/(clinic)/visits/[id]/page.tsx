"use client";

import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { useProtectedSession } from "../../../../components/clinic-shell";
import { ClinicalForm, type ClinicalFormHandle } from "../../../../components/visits/clinical-form";
import { ClaimExtension } from "../../../../components/visits/claim-extension";
import { CompletionPanel } from "../../../../components/visits/completion";
import { FollowupDecisions } from "../../../../components/visits/followup-decisions";
import { OperationalView } from "../../../../components/visits/operational-view";
import { clearVisitHandoff, takeVisitHandoff, type VisitHandoff } from "../../../../components/visits/visit-handoff";
import {
  UUID, isPriorDayOpen, readAppointmentContext, readVisitDetail,
  type AppointmentContext, type VisitDetail,
} from "../../../../components/visits/visit-model";
import styles from "../../../../components/visits/visits.module.css";
import { ApiError, type ApiEnvelope } from "../../../../lib/api";
import { formatCairoDate, formatCairoInstant } from "../../../../lib/format";

type Loaded = {
  visit: VisitDetail;
  source: AppointmentContext | null;
  confirmed: AppointmentContext | null;
  handoff: VisitHandoff | null;
};

/**
 * Verified Visit entry: a fresh session-bound Visit read on entry, reload and
 * direct navigation. Supplied handoff expectations (Visit/Appointment/
 * Patient/original date/expected Doctor) are matched before identity is
 * composed or any action is enabled; missing, foreign or mismatched targets
 * get one generic unavailable state.
 */
export default function VisitPage() {
  const params = useParams();
  const visitId = typeof params.id === "string" ? params.id : "";
  const t = useTranslations("visit");
  const locale = useLocale();
  const { session, signal: sessionSignal, request, recovery, ready } = useProtectedSession();
  const doctor = session.role === "DOCTOR_OWNER";
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "unavailable">("loading");
  const [refreshFailed, setRefreshFailed] = useState(false);
  const loadedRef = useRef<Loaded | null>(null);
  const handoffRef = useRef<VisitHandoff | null>(null);
  const handoffTaken = useRef(false);
  const loadSequence = useRef(0);
  const clinicalHandle = useRef<ClinicalFormHandle | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async (): Promise<VisitDetail | null> => {
    const sequence = ++loadSequence.current;
    const signal = AbortSignal.any([sessionSignal, AbortSignal.timeout(15_000)]);
    try {
      if (!UUID.test(visitId)) throw new ApiError(404, "UNAVAILABLE");
      if (!handoffTaken.current) {
        handoffTaken.current = true;
        handoffRef.current = takeVisitHandoff(visitId, session.session_marker);
      }
      const handoff = handoffRef.current;
      const { data } = await request<ApiEnvelope<unknown>>(`/api/visits/${visitId}`, { signal });
      const visit = readVisitDetail(data, visitId, doctor);
      if (handoff && (
        (handoff.appointmentId && handoff.appointmentId !== visit.appointment_id) ||
        (handoff.patientId && handoff.patientId !== visit.patient_id) ||
        (handoff.doctorStaffId && handoff.doctorStaffId !== visit.doctor_staff_id) ||
        (handoff.serviceDate && handoff.serviceDate !== visit.service_date))) {
        throw new ApiError(404, "UNAVAILABLE");
      }
      signal.throwIfAborted();
      // Selected-record context only: the Visit's own Appointment for the
      // source decision, and the History-selected confirmed Appointment for
      // extension. Optional enrichment failure never enables an action.
      let source: AppointmentContext | null = null;
      try {
        const reply = await request<ApiEnvelope<unknown>>(
          `/api/appointments/${visit.appointment_id}`, { signal });
        const context = readAppointmentContext(reply.data, visit.appointment_id);
        if (context.patient_id === visit.patient_id &&
            context.doctor_staff_id === visit.doctor_staff_id &&
            context.service_date === visit.service_date) source = context;
      } catch { if (signal.aborted) throw new ApiError(503, "UNAVAILABLE"); }
      let confirmed: AppointmentContext | null = null;
      if (handoff?.confirmedAppointmentId) {
        try {
          const reply = await request<ApiEnvelope<unknown>>(
            `/api/appointments/${handoff.confirmedAppointmentId}`, { signal });
          confirmed = readAppointmentContext(reply.data, handoff.confirmedAppointmentId);
        } catch { if (signal.aborted) throw new ApiError(503, "UNAVAILABLE"); }
      }
      signal.throwIfAborted();
      if (sequence !== loadSequence.current || sessionSignal.aborted) return null;
      const next = { visit, source, confirmed, handoff };
      loadedRef.current = next;
      setLoaded(next);
      setRefreshFailed(false);
      setPhase("ready");
      return visit;
    } catch {
      if (sequence === loadSequence.current && !sessionSignal.aborted) {
        if (loadedRef.current) {
          // Refresh failure keeps the last verified state and any permitted
          // unsaved draft mounted, but marks it stale: every mutation control
          // stays blocked until a fresh authorized read revalidates identity
          // and revisions. Only initial load is generic unavailable.
          setRefreshFailed(true);
          setPhase("ready");
        } else {
          setLoaded(null);
          setPhase("unavailable");
        }
      }
      return null;
    }
  }, [visitId, session.session_marker, sessionSignal, request, doctor]);

  useEffect(() => {
    if (!ready) return;
    if (!loadedRef.current) setPhase("loading");
    void load();
  }, [ready, load]);
  useEffect(() => () => clearVisitHandoff(), []);

  const refresh = useCallback(() => { void load(); }, [load]);

  if (phase !== "ready" || !loaded) {
    return <div className={styles.page}>
      <header className={styles.heading}>
        <h1 ref={heading} tabIndex={-1}>{t("title")}</h1>
      </header>
      {phase === "loading"
        ? <p role="status">{t("loading")}</p>
        : <>
            <p role="alert" className={styles.error}>{t("unavailable")}</p>
            <p className={styles.muted}>{t("unavailableDetail")}</p>
            <div className={styles.actions}>
              <button type="button" className="button-secondary"
                disabled={recovery.locked}
                onClick={() => { setPhase("loading"); void load(); }}>{t("retry")}</button>
            </div>
          </>}
    </div>;
  }

  const { visit, source, confirmed, handoff } = loaded;
  const priorDay = isPriorDayOpen(visit, handoff?.authoritativeCairoDate ?? null);
  return <div className={styles.page}>
    <header className={styles.identityHeader}>
      <div className={styles.heading}>
        <h1 ref={heading} tabIndex={-1}>
          {handoff?.patientName
            ? <bdi dir="auto">{handoff.patientName}</bdi>
            : t("title")}
        </h1>
        <button type="button" className="button-secondary" disabled={recovery.locked}
          onClick={refresh}>{t("refresh")}</button>
      </div>
      <dl className={styles.details}>
        <div><dt>{t("serviceDate")}</dt>
          <dd className={styles.numeric}>{formatCairoDate(visit.service_date, locale)}</dd></div>
        <div><dt>{t("status")}</dt>
          <dd>{t.has(`values.${visit.status}`) ? t(`values.${visit.status}`) : visit.status}</dd></div>
        <div><dt>{t("admittedAt")}</dt>
          <dd className={styles.numeric}>{formatCairoInstant(visit.admitted_at, locale)}</dd></div>
        {(handoff?.bookingNumber ?? source?.number) !== undefined &&
          <div><dt>{t("bookingNumber")}</dt>
            <dd className={styles.numeric}>{handoff?.bookingNumber ?? source?.number}</dd></div>}
        {(handoff?.lane ?? source?.lane) &&
          <div><dt>{t("lane")}</dt>
            <dd>{t.has(`values.${handoff?.lane ?? source?.lane}`)
              ? t(`values.${handoff?.lane ?? source?.lane}`) : handoff?.lane ?? source?.lane}</dd></div>}
      </dl>
      {refreshFailed && <div>
        <p role="alert" className={styles.error}>{t("refreshFailed")}</p>
        <div className={styles.actions}>
          <button type="button" className="button-secondary" disabled={recovery.locked}
            onClick={refresh}>{t("revalidate")}</button>
        </div>
      </div>}
      {priorDay && <p role="status" className={styles.status}>{t("priorDayOpen")}</p>}
      <nav className={styles.inPageLinks} aria-label={t("visitActions")}>
        <a href="#visit-actions">{t("visitActions")}</a>
        <a href="#visit-followup">{t("followup")}</a>
      </nav>
    </header>
    <div id="visit-actions" tabIndex={-1}>
      {doctor
        ? <ClinicalForm key={visit.visit_id} visit={visit} stale={refreshFailed} onSaved={refresh}
            registerHandle={handle => { clinicalHandle.current = handle; }} />
        : <OperationalView visit={visit} />}
    </div>
    <CompletionPanel visit={visit} doctor={doctor} stale={refreshFailed}
      clinicalHandle={() => clinicalHandle.current}
      refreshVisit={load} onSettled={refresh} />
    <div id="visit-followup" tabIndex={-1}>
      <FollowupDecisions visit={visit} control={source?.decision_control ?? null}
        stale={refreshFailed} onSettled={refresh} />
    </div>
    <ClaimExtension visit={visit} confirmed={confirmed} stale={refreshFailed} onSettled={refresh} />
  </div>;
}
