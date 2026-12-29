"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../../lib/api";
import { formatCairoInstant } from "../../../lib/format";
import { cairoToday } from "../../../components/appointments/calendar";
import { useProtectedSession } from "../../../components/clinic-shell";
import { AdmissionPanel } from "../../../components/queue/admission";
import { DoctorControlsPanel } from "../../../components/queue/doctor-controls";
import { ControlsSummary, LaneSection, RoutineTurnNote } from "../../../components/queue/lanes";
import { PlacementPanel } from "../../../components/queue/placement";
import {
  fetchLaneSnapshot, laneHead, readVisit, sameControls,
  type AdmitProjection, type QueueEntry, type QueueLane, type VisitSummary,
} from "../../../components/queue/queue-model";
import { rememberVisitHandoff } from "../../../components/visits/visit-handoff";
import styles from "../../../components/queue/queue.module.css";

type Lanes = { MAIN: QueueLane | null; EMERGENCY: QueueLane | null };
type Selected = { lane: QueueLane; entry: QueueEntry };
type Announcement = { role: "status" | "alert"; key: string };

export default function ReceptionPage() {
  const t = useTranslations("queue");
  const locale = useLocale();
  const { request, signal, recovery, session, ready } = useProtectedSession();
  const heading = useRef<HTMLHeadingElement>(null);
  const receiptHeading = useRef<HTMLHeadingElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const loadSequence = useRef(0);
  const dateRef = useRef("");
  const pendingAnnouncement = useRef<"confirmed" | "conflict" | null>(null);
  const [date, setDate] = useState("");
  const [lanes, setLanes] = useState<Lanes>({ MAIN: null, EMERGENCY: null });
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "error" | "denied">("idle");
  const [generation, setGeneration] = useState(0);
  const [selected, setSelected] = useState<Selected | null>(null);
  const [doctorTarget, setDoctorTarget] = useState<{ lane: QueueLane; entry: QueueEntry | null } | null>(null);
  const [placing, setPlacing] = useState(false);
  const [admitted, setAdmitted] = useState<AdmitProjection | null>(null);
  const [visit, setVisit] = useState<VisitSummary | null>(null);
  const [visitPhase, setVisitPhase] = useState<"idle" | "loading" | "ready" | "unavailable">("idle");
  const [visitCheck, setVisitCheck] = useState(0);
  const [announcement, setAnnouncement] = useState<Announcement | null>(null);
  const owner = session.role === "DOCTOR_OWNER";

  useEffect(() => { const today = cairoToday(); dateRef.current = today; setDate(today); }, []);

  const load = useCallback(async (day: string, scope: AbortSignal) => {
    const sequence = ++loadSequence.current;
    setPhase("loading");
    try {
      const [main, emergency] = await Promise.all([
        fetchLaneSnapshot(request, day, "MAIN", scope),
        fetchLaneSnapshot(request, day, "EMERGENCY", scope),
      ]);
      scope.throwIfAborted();
      if (sequence !== loadSequence.current || day !== dateRef.current) return;
      if (!sameControls(main, emergency)) throw new ApiError(409, "STALE_REVISION");
      setLanes({ MAIN: main, EMERGENCY: emergency });
      setPhase("ready");
      const pending = pendingAnnouncement.current;
      pendingAnnouncement.current = null;
      if (pending) setAnnouncement({ role: pending === "confirmed" ? "status" : "alert",
        key: pending === "confirmed" ? "changeSaved" : "conflict" });
    } catch (error) {
      if (scope.aborted || sequence !== loadSequence.current || day !== dateRef.current) return;
      setPhase(error instanceof ApiError && [401, 403, 404].includes(error.status) ? "denied" : "error");
      const pending = pendingAnnouncement.current;
      pendingAnnouncement.current = null;
      if (pending) setAnnouncement({ role: "alert",
        key: pending === "confirmed" ? "changeSavedUnavailable" : "conflictUnavailable" });
    }
  }, [request]);

  useEffect(() => {
    if (!date || !ready) return;
    const controller = new AbortController();
    const scope = AbortSignal.any([signal, controller.signal]);
    void load(date, scope);
    return () => controller.abort();
  }, [date, ready, generation, signal, load]);

  useEffect(() => {
    if (!admitted) return;
    const controller = new AbortController();
    const scope = AbortSignal.any([signal, controller.signal]);
    setVisit(null);
    setVisitPhase("loading");
    (async () => {
      try {
        const { data } = await request<ApiEnvelope<unknown>>(`/api/visits/${admitted.visit_id}`, { signal: scope });
        scope.throwIfAborted();
        setVisit(readVisit(data, admitted));
        setVisitPhase("ready");
      } catch {
        if (!scope.aborted) setVisitPhase("unavailable");
      }
    })();
    return () => controller.abort();
  }, [admitted, request, signal, visitCheck]);

  function refresh(result?: "confirmed" | "conflict") {
    pendingAnnouncement.current = result ?? null;
    setPhase("loading");
    setSelected(null);
    setDoctorTarget(null);
    setPlacing(false);
    setAnnouncement(null);
    setGeneration(previous => previous + 1);
  }

  function restoreFocus() {
    requestAnimationFrame(() => {
      if (recovery.isLocked()) return;
      const target = opener.current;
      if (target?.isConnected && !target.matches(":disabled")) target.focus();
      else heading.current?.focus();
    });
  }

  function closePanel() {
    if (recovery.isLocked()) return;
    setSelected(null); setDoctorTarget(null); setPlacing(false);
    restoreFocus();
  }

  function openFrom(entry: QueueEntry, lane: QueueLane, button: HTMLElement, panel: "admit" | "doctor") {
    if (recovery.isLocked() || phase !== "ready") return;
    opener.current = button;
    if (panel === "admit") { setSelected({ lane, entry }); setDoctorTarget(null); }
    else { setDoctorTarget({ lane, entry }); setSelected(null); }
    setPlacing(false);
  }

  function openPlacement(button: HTMLElement) {
    if (recovery.isLocked() || phase !== "ready" || !lanes.MAIN) return;
    opener.current = button;
    setSelected(null); setDoctorTarget(null); setPlacing(true);
  }

  function openDoctorControls(button: HTMLElement) {
    if (recovery.isLocked() || phase !== "ready" || !lanes.MAIN) return;
    opener.current = button;
    setSelected(null); setPlacing(false);
    setDoctorTarget({ lane: lanes.MAIN, entry: null });
  }

  function showAdmitted(receipt: AdmitProjection) {
    setSelected(null); setDoctorTarget(null);
    setAdmitted(receipt);
    setAnnouncement({ role: "status", key: "admitted" });
    setGeneration(previous => previous + 1);
    requestAnimationFrame(() => receiptHeading.current?.focus());
  }

  function changeDate(value: string) {
    if (recovery.isLocked()) return;
    dateRef.current = value;
    loadSequence.current += 1;
    pendingAnnouncement.current = null;
    setDate(value); setSelected(null); setDoctorTarget(null); setPlacing(false);
    setAdmitted(null); setVisit(null); setVisitPhase("idle"); setAnnouncement(null);
    if (!value) { setLanes({ MAIN: null, EMERGENCY: null }); setPhase("idle"); return; }
    setPhase("loading");
  }

  const main = lanes.MAIN;
  const mode = main?.admission_mode;
  const canAdmit = !!main && !main.paused &&
    (mode === "BOTH" || mode === "DOCTOR" && owner || mode === "RECEPTIONIST" && !owner);

  return <div className={styles.page}>
    <header className={styles.heading}>
      <div>
        <h1 ref={heading} tabIndex={-1}>{t("title")}</h1>
        <p className={styles.intro}>{t("intro")}</p>
      </div>
    </header>
    <div className={styles.toolbar}>
      <label className={styles.field}><span>{t("date")}</span>
        <input type="date" required value={date} disabled={recovery.locked}
          onChange={event => changeDate(event.target.value)} />
      </label>
      <button type="button" className="button-secondary" disabled={recovery.locked || !date || phase === "loading"}
        onClick={() => refresh()}>{t("refresh")}</button>
      {owner && main && <button type="button" className="button-secondary" disabled={recovery.locked || phase !== "ready"}
        onClick={event => openDoctorControls(event.currentTarget)}>{t("doctorControlsLane")}</button>}
    </div>
    <p role="status" className={announcement?.role === "status" ? styles.status : styles.visuallyHidden}>
      {announcement?.role === "status" ? t(announcement.key) : null}
    </p>
    <p role="alert" className={announcement?.role === "alert" ? styles.error : styles.visuallyHidden}>
      {announcement?.role === "alert" ? t(announcement.key) : null}
    </p>
    {!date && <p className={styles.muted}>{t("chooseDate")}</p>}
    {phase === "loading" && <p role="status">{t("loading")}</p>}
    {phase === "error" && <p role="alert" className={styles.error}>{t("errorRefresh")}</p>}
    {phase === "denied" && <p role="alert" className={styles.error}>{t("denied")}</p>}
    {phase === "ready" && main && lanes.EMERGENCY && <>
      <ControlsSummary lane={main} />
      <RoutineTurnNote lane={main} />
      {main.paused && <p role="alert" className={styles.error}>{t("pausedNote")}</p>}
      {!canAdmit && <p className={styles.muted}>{t("admissionUnavailable")}</p>}
      <div className={styles.lanes}>
        {(["MAIN", "EMERGENCY"] as const).map(key => lanes[key] && <LaneSection key={key}
          lane={lanes[key]!} locked={recovery.locked} canAdmit={canAdmit} canPlace={!owner}
          canDoctor={owner}
          onAdmit={(entry, button) => openFrom(entry, lanes[key]!, button, "admit")}
          onDoctor={(entry, button) => openFrom(entry, lanes[key]!, button, "doctor")}
          onPlace={openPlacement} />)}
      </div>
    </>}
    {placing && main && <PlacementPanel stale={phase !== "ready"} date={main.service_date} onClose={closePanel} onDone={result => { refresh(result); restoreFocus(); }} />}
    {selected && (() => {
      const lane = lanes[selected.lane.lane] ?? selected.lane;
      const entry = lane.entries.find(
        candidate => candidate.queue_entry_id === selected.entry.queue_entry_id);
      if (!entry) return null;
      return <AdmissionPanel key={`admit:${entry.queue_entry_id}`} stale={phase !== "ready"}
        lane={lane} entry={entry} head={laneHead(lane)}
        onClose={closePanel} onAdmitted={showAdmitted}
        onConflict={() => refresh("conflict")} />;
    })()}
    {doctorTarget && (() => {
      const lane = lanes[doctorTarget.lane.lane] ?? doctorTarget.lane;
      const target = doctorTarget.entry;
      const entry = target
        ? lane.entries.find(candidate => candidate.queue_entry_id === target.queue_entry_id) ?? null
        : null;
      if (target && !entry) return null;
      return <DoctorControlsPanel key={`doctor:${entry?.queue_entry_id ?? "lane"}`} stale={phase !== "ready"}
        lane={lane} entry={entry} onClose={closePanel}
        onRefresh={result => {
          // Doctor commands keep their panel open; the page announcement
          // region still publishes the localized confirmed/conflict outcome
          // once the refreshed lanes apply, exactly as placement does.
          pendingAnnouncement.current = result ?? null;
          setAnnouncement(null);
          setPhase("loading");
          setGeneration(previous => previous + 1);
        }} />;
    })()}
    {admitted && <section className={styles.receipt} aria-labelledby="admitted-title">
      <h2 id="admitted-title" ref={receiptHeading} tabIndex={-1}>{t("admittedTitle")}</h2>
      <dl>
        <div><dt>{t("admittedVisit")}</dt><dd><bdi dir="ltr">{admitted.visit_id}</bdi></dd></div>
        <div><dt>{t("appointment")}</dt><dd><bdi dir="ltr">{admitted.appointment_id}</bdi></dd></div>
        <div><dt>{t("patient")}</dt><dd><bdi dir="ltr">{admitted.patient_id}</bdi></dd></div>
        <div><dt>{t("date")}</dt><dd className={styles.numeric}>{admitted.service_date}</dd></div>
        <div><dt>{t("lane")}</dt><dd>{t(admitted.lane === "MAIN" ? "mainLane" : "emergencyLane")}</dd></div>
        <div><dt>{t("admittedAt")}</dt><dd>{formatCairoInstant(admitted.admitted_at, locale)}</dd></div>
        <div><dt>{t("routineCursor")}</dt><dd className={styles.numeric}>{admitted.routine_cursor}</dd></div>
      </dl>
      <p role="status" className={visitPhase === "unavailable" ? styles.error : styles.muted}>
        {visitPhase === "loading" ? t("loadingVisit")
          : visitPhase === "unavailable" ? t("visitUnavailable")
          : visit ? `${t("visitStatus")}: ${t.has("values." + visit.status) ? t("values." + visit.status) : visit.status} · ${t("visitRevision")}: ${visit.visit_revision}` : ""}
      </p>
      {visitPhase === "ready" && visit && <div className={styles.actions}>
        <Link href={`/visits/${visit.visit_id}`} prefetch={false} className="button-primary"
          aria-disabled={recovery.locked}
          onNavigate={event => {
            if (recovery.isLocked()) { event.preventDefault(); return; }
            rememberVisitHandoff({
              sessionMarker: session.session_marker, visitId: visit.visit_id,
              appointmentId: admitted.appointment_id, patientId: admitted.patient_id,
              serviceDate: admitted.service_date, lane: admitted.lane,
            });
          }}>{t("openVisit")}</Link>
      </div>}
      {visitPhase === "unavailable" && <div className={styles.actions}>
        <button type="button" className="button-secondary" disabled={recovery.locked}
          onClick={() => setVisitCheck(previous => previous + 1)}>{t("visitRecheck")}</button>
      </div>}
    </section>}
  </div>;
}
