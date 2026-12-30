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
  DeniedTargetError, UUID, isPriorDayOpen, readAppointmentContext, readVisitDetail,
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
const SUPPORTED_TARGET_STATUSES = ["Booked", "Waiting", "In Examination"];

function matchesHandoff(visit: VisitDetail, handoff: VisitHandoff | null): boolean {
  return !handoff ||
    (!(handoff.appointmentId && handoff.appointmentId !== visit.appointment_id) &&
     !(handoff.patientId && handoff.patientId !== visit.patient_id) &&
     !(handoff.doctorStaffId && handoff.doctorStaffId !== visit.doctor_staff_id) &&
     !(handoff.serviceDate && handoff.serviceDate !== visit.service_date));
}

function matchesConfirmed(
  confirmed: AppointmentContext, visit: VisitDetail, handoff: VisitHandoff,
): boolean {
  const control = confirmed.followup_control;
  // Dedicated evidence is the frozen-deadline authority across Booked,
  // Waiting and In Examination; the legacy outer deadline may be null
  // once the target is admitted and only mirrors it while present.
  const frozen = control?.extension_evidence?.approved_deadline ??
    control?.approved_deadline ?? null;
  // A lawful terminal target retains its claim identity with null dedicated
  // evidence; retaining it as enrichment preserves historical feedback on
  // refresh instead of definitively clearing the whole Visit workspace.
  // Present evidence with a contradictory frozen deadline still denies.
  const terminal = ["Completed", "Cancelled", "No-show"].includes(confirmed.status);
  const evidence = control?.extension_evidence ?? null;
  return confirmed.id === handoff.confirmedAppointmentId &&
    (SUPPORTED_TARGET_STATUSES.includes(confirmed.status) || terminal) &&
    confirmed.service_type === "FOLLOW_UP" &&
    confirmed.patient_id === visit.patient_id &&
    confirmed.doctor_staff_id === visit.doctor_staff_id &&
    control !== null &&
    control.source_visit_id === visit.visit_id &&
    (!handoff.confirmedClaimId || control.claim_id === handoff.confirmedClaimId) &&
    (!handoff.confirmedApprovedDeadline || frozen === handoff.confirmedApprovedDeadline ||
      (terminal && evidence === null));
}

function isDefinitive(error: unknown): boolean {
  return error instanceof DeniedTargetError ||
    (error instanceof ApiError && [401, 403, 404].includes(error.status));
}

type ProtectedRequest = typeof import("../../../../lib/api").apiRequest;

async function readSourceContext(
  request: ProtectedRequest, visit: VisitDetail, signal: AbortSignal,
): Promise<AppointmentContext | null> {
  const reply = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${visit.appointment_id}`, { signal });
  const context = readAppointmentContext(reply.data, visit.appointment_id);
  // A mismatched owning Appointment is definitive linked-identity denial,
  // not absent enrichment and not a recoverable stale read: the caller
  // clears protected identity, drafts and actions. Transient failures
  // (network/timeout/5xx from the request itself) remain recoverable.
  if (context.patient_id !== visit.patient_id ||
      context.doctor_staff_id !== visit.doctor_staff_id ||
      context.service_date !== visit.service_date) {
    throw new DeniedTargetError();
  }
  return context;
}

async function readConfirmedContext(
  request: ProtectedRequest, visit: VisitDetail, handoff: VisitHandoff, signal: AbortSignal,
): Promise<AppointmentContext> {
  const reply = await request<ApiEnvelope<unknown>>(
    `/api/appointments/${handoff.confirmedAppointmentId!}`, { signal });
  const context = readAppointmentContext(reply.data, handoff.confirmedAppointmentId!);
  if (!matchesConfirmed(context, visit, handoff)) throw new DeniedTargetError();
  return context;
}

/**
 * Verified Visit entry: a fresh session-bound Visit read on entry, reload and
 * direct navigation. Supplied handoff expectations (Visit/Appointment/
 * Patient/original date/expected Doctor) are matched before identity is
 * composed or any action is enabled; missing, foreign or mismatched targets
 * get one generic unavailable state and clear all protected state.
 */
export default function VisitPage() {
  const params = useParams();
  const visitId = typeof params.id === "string" ? params.id : "";
  const t = useTranslations("visit");
  const locale = useLocale();
  const { session, signal: sessionSignal, request, recovery, ready } = useProtectedSession();
  const doctor = session.role === "DOCTOR_OWNER";
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [generation, setGeneration] = useState(0);
  const [phase, setPhase] = useState<"loading" | "ready" | "unavailable">("loading");
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [revalidating, setRevalidating] = useState(false);
  const loadedRef = useRef<Loaded | null>(null);
  const handoffRef = useRef<VisitHandoff | null>(null);
  const handoffTaken = useRef(false);
  const loadSequence = useRef(0);
  const invalidated = useRef(false);
  const clinicalHandle = useRef<ClinicalFormHandle | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const clearProtected = useCallback(() => {
    loadSequence.current++;
    invalidated.current = true;
    loadedRef.current = null;
    handoffRef.current = null;
    clinicalHandle.current = null;
    clearVisitHandoff();
    setLoaded(null);
    setRefreshFailed(false);
    setPhase("unavailable");
  }, []);

  const load = useCallback(async (): Promise<VisitDetail | null> => {
    const sequence = ++loadSequence.current;
    invalidated.current = false;
    // Lock every mutation synchronously while a revalidation is in flight;
    // the previous verified facts may be superseded by the incoming read.
    if (loadedRef.current) setRevalidating(true);
    const signal = AbortSignal.any([sessionSignal, AbortSignal.timeout(15_000)]);
    // The publication fence is generation/authority based only: the request
    // deadline must not fence out its own timeout, which is a recoverable
    // stale outcome for the current generation, never a publication.
    const fenced = () => sequence === loadSequence.current &&
      !sessionSignal.aborted && !invalidated.current;
    const endRevalidation = () => {
      if (sequence === loadSequence.current) setRevalidating(false);
    };
    try {
      if (!UUID.test(visitId)) throw new DeniedTargetError();
      if (!handoffTaken.current) {
        handoffTaken.current = true;
        handoffRef.current = takeVisitHandoff(visitId, session.session_marker);
      }
      const handoff = handoffRef.current;
      const { data } = await request<ApiEnvelope<unknown>>(`/api/visits/${visitId}`, { signal });
      const visit = readVisitDetail(data, visitId, doctor);
      if (!matchesHandoff(visit, handoff) ||
          (loadedRef.current &&
           (loadedRef.current.visit.visit_id !== visit.visit_id ||
            loadedRef.current.visit.appointment_id !== visit.appointment_id ||
            loadedRef.current.visit.patient_id !== visit.patient_id ||
            loadedRef.current.visit.doctor_staff_id !== visit.doctor_staff_id ||
            loadedRef.current.visit.service_date !== visit.service_date))) {
        throw new DeniedTargetError();
      }
      if (!fenced()) { endRevalidation(); return null; }
      // Selected-record context only: the Visit's own Appointment for the
      // source decision, and the History-selected confirmed Appointment for
      // extension. Optional enrichment failure (including this load's own
      // deadline) leaves actions stale-locked; it never enables an action.
      // Definitive denial still clears protected state below.
      let stale = false;
      let source: AppointmentContext | null = null;
      try { source = await readSourceContext(request, visit, signal); }
      catch (error) {
        if (isDefinitive(error)) throw error;
        stale = true;
      }
      let confirmed: AppointmentContext | null = null;
      if (handoff?.confirmedAppointmentId) {
        try { confirmed = await readConfirmedContext(request, visit, handoff, signal); }
        catch (error) {
          if (isDefinitive(error)) throw error;
          stale = true;
        }
      }
      if (!fenced()) { endRevalidation(); return null; }
      const next: Loaded = { visit, source, confirmed, handoff };
      loadedRef.current = next;
      setLoaded(next);
      setGeneration(value => value + 1);
      setRefreshFailed(stale);
      setPhase("ready");
      endRevalidation();
      return visit;
    } catch (error) {
      endRevalidation();
      if (sessionSignal.aborted || !fenced()) return null;
      if (isDefinitive(error)) {
        clearProtected();
        return null;
      }
      if (loadedRef.current) {
        // Recoverable failure (including timeout) keeps the last verified
        // state and any permitted unsaved draft mounted, but marks it stale:
        // every mutation control stays blocked until a fresh authorized read
        // revalidates identity and revisions. Only initial load with no
        // verified Visit is generic unavailable.
        setRefreshFailed(true);
        setPhase("ready");
      } else {
        setLoaded(null);
        setPhase("unavailable");
      }
      return null;
    }
  }, [visitId, session.session_marker, sessionSignal, request, doctor, clearProtected]);

  useEffect(() => {
    if (!ready) return;
    if (!loadedRef.current) setPhase("loading");
    void load();
  }, [ready, load]);
  useEffect(() => () => clearVisitHandoff(), []);

  const refresh = useCallback(() => {
    if (!invalidated.current && !sessionSignal.aborted) void load();
  }, [load, sessionSignal]);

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
        ? <ClinicalForm key={visit.visit_id} visit={visit} stale={refreshFailed || revalidating} onSaved={refresh}
            registerHandle={handle => { clinicalHandle.current = handle; }} />
        : <OperationalView key={visit.visit_id} visit={visit} />}
    </div>
    <CompletionPanel visit={visit} doctor={doctor} stale={refreshFailed || revalidating}
      clinicalHandle={() => clinicalHandle.current}
      refreshVisit={load} onSettled={refresh} />
    <div id="visit-followup" tabIndex={-1}>
      <FollowupDecisions visit={visit} control={source?.decision_control ?? null}
        stale={refreshFailed || revalidating} onSettled={refresh} />
    </div>
    <ClaimExtension visit={visit} confirmed={confirmed} generation={generation}
      claimId={handoff?.confirmedClaimId}
      frozenApprovedDeadline={handoff?.confirmedApprovedDeadline}
      stale={refreshFailed || revalidating} onSettled={refresh} />
  </div>;
}
