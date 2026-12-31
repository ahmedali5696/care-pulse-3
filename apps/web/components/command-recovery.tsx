"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, bindProtectedRequest, type ApiEnvelope, type RecoveryCommand, type Session } from "../lib/api";
import { formatCairoDate } from "../lib/format";
import { validateReceipt, verifyFrozenSnapshot, type BookingBody, type BookingReceipt } from "./appointments/booking-model";
import { isDeniedTargetError } from "./visits/visit-model";
import type { DetachedGuardedRecovery, GuardedEvidence } from "./appointments/guarded-recovery";
import { ServiceSnapshot } from "./appointments/service-price";
import type { PatientFields, ReadPatient } from "./patients/patient-model";
import styles from "./clinic-shell.module.css";

type RecoveryEvidence =
  | GuardedEvidence
  | { kind: "registration"; patient: Pick<ReadPatient, "id" | "name_parts"> }
  | { kind: "current"; patient: Pick<ReadPatient, "id" | "name_parts" | "archived" | "demographic_revision" | "lifecycle_revision">; comparisons: { field: keyof PatientFields; intended: unknown; current: unknown }[]; requestedArchived?: boolean; differs: boolean };

type Pending = {
  command: RecoveryCommand;
  session: Session;
  pathname: string;
  attempt: AbortController;
  detached: boolean;
  busy: boolean;
  error: boolean;
  receipt?: BookingReceipt;
  recoverGuarded?: DetachedGuardedRecovery;
  evidence?: RecoveryEvidence;
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function recoverBooking(pending: Pending, request: ReturnType<typeof bindProtectedRequest>, signal: AbortSignal): Promise<RecoveryEvidence> {
  const { command } = pending;
  const body = command.body as BookingBody;
  let receipt = pending.receipt;
  if (!receipt) {
    const query = new URLSearchParams({ patient_id: body.patient_id, service_date: body.service_date, limit: "25" });
    await request("/api/appointments?" + query, { signal });
    const { data } = await request<ApiEnvelope<BookingReceipt>>(command.path, { method: "POST", body, idempotencyKey: command.key, signal });
    receipt = validateReceipt(data, body);
    signal.throwIfAborted();
    pending.receipt = receipt;
  }
  const { data: current } = await request<ApiEnvelope<BookingReceipt>>("/api/appointments/" + receipt.id, { signal });
  verifyFrozenSnapshot(current, receipt);
  return { kind: "booking", receipt };
}

async function recoverRoutineIntake(
  pending: Pending,
  request: ReturnType<typeof bindProtectedRequest>,
  signal: AbortSignal,
): Promise<RecoveryEvidence> {
  const { command } = pending;
  const body = command.body as BookingBody;
  const query = new URLSearchParams({ patient_id: body.patient_id, service_date: body.service_date, limit: "25" });
  await request("/api/appointments?" + query, { signal });
  signal.throwIfAborted();
  const { data } = await request<ApiEnvelope<BookingReceipt>>(command.path, {
    method: "POST", body: command.body, idempotencyKey: command.key, signal,
  });
  signal.throwIfAborted();
  const receipt = validateReceipt(data, body, "Waiting", "ROUTINE", "MAIN");
  const { data: current } = await request<ApiEnvelope<BookingReceipt>>(
    "/api/appointments/" + receipt.id, { signal });
  signal.throwIfAborted();
  verifyFrozenSnapshot(current, receipt);
  return { kind: "booking", receipt };
}

async function recoverPatient(pending: Pending, request: ReturnType<typeof bindProtectedRequest>, signal: AbortSignal): Promise<RecoveryEvidence> {
  const { command } = pending;
  if (command.path === "/api/patients") {
    const { data: patient } = await request<ApiEnvelope<ReadPatient>>(command.path, { method: "POST", body: command.body, idempotencyKey: command.key, signal });
    if (!patient || typeof patient.id !== "string" || !UUID.test(patient.id) || !Array.isArray(patient.name_parts) ||
        JSON.stringify(patient.name_parts) !== JSON.stringify((command.body as PatientFields).name_parts) ||
        patient.demographic_revision !== 0 || patient.lifecycle_revision !== 0 || patient.archived !== false) throw new ApiError(503, "UNAVAILABLE");
    return { kind: "registration", patient: { id: patient.id, name_parts: patient.name_parts } };
  }
  const [, , , id, action] = command.path.split("/");
  const { data: patient } = await request<ApiEnvelope<ReadPatient>>("/api/patients/" + id, { signal });
  if (!patient || patient.id !== id || !Array.isArray(patient.name_parts) || typeof patient.archived !== "boolean" ||
      !Number.isSafeInteger(patient.demographic_revision) || !Number.isSafeInteger(patient.lifecycle_revision)) throw new ApiError(503, "UNAVAILABLE");
  const { expected_demographic_revision, expected_lifecycle_revision } = command.body as Record<string, unknown>;
  const baseline = command.method === "PATCH" ? patient.demographic_revision : patient.lifecycle_revision;
  const expected = command.method === "PATCH" ? expected_demographic_revision : expected_lifecycle_revision;
  if (typeof expected !== "number" || baseline < expected) throw new ApiError(503, "UNAVAILABLE");
  const comparisons = command.method === "PATCH" ? Object.entries(command.body).filter(([field]) => field !== "expected_demographic_revision")
    .map(([field, intended]) => ({ field: field as keyof PatientFields, intended, current: patient[field as keyof PatientFields] })) : [];
  const requestedArchived = action === "archive" ? true : action === "unarchive" ? false : undefined;
  return { kind: "current", patient: { id, name_parts: patient.name_parts, archived: patient.archived,
    demographic_revision: patient.demographic_revision, lifecycle_revision: patient.lifecycle_revision }, comparisons, requestedArchived,
    differs: comparisons.some(({ intended, current }) => JSON.stringify(intended) !== JSON.stringify(current)) ||
      (requestedArchived !== undefined && requestedArchived !== patient.archived) };
}

export function useCommandRecovery(session: Session, signal: AbortSignal, pathname: string) {
  const current = useRef<Pending | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [generation, setGeneration] = useState(0);
  const publish = useCallback((next: Pending | null) => { current.current = next; setPending(next ? { ...next } : null); }, []);
  const clear = useCallback(() => {
    current.current?.attempt.abort();
    publish(null);
  }, [publish]);

  useEffect(() => {
    if (signal.aborted) { clear(); return; }
    signal.addEventListener("abort", clear, { once: true });
    return () => signal.removeEventListener("abort", clear);
  }, [signal, clear]);

  const begin = useCallback((command: RecoveryCommand, recoverGuarded?: DetachedGuardedRecovery) => {
    if (signal.aborted) return null;
    const active = current.current;
    if (active) return active.command === command && !active.detached ? active.attempt.signal : null;
    const attempt = new AbortController();
    publish({ command, session, pathname, attempt, detached: false, busy: false, error: false, recoverGuarded });
    return attempt.signal;
  }, [session, signal, pathname, publish]);

  const finish = useCallback((command: RecoveryCommand) => {
    if (current.current?.command === command && !current.current.detached) publish(null);
  }, [publish]);

  const detach = useCallback((command: RecoveryCommand) => {
    const active = current.current;
    if (active?.command !== command || active.detached) return;
    active.attempt.abort();
    publish({ ...active, detached: true });
  }, [publish]);

  const rememberReceipt = useCallback((command: RecoveryCommand, receipt: BookingReceipt) => {
    const active = current.current;
    if (active?.command === command && !active.detached && !active.attempt.signal.aborted) active.receipt = receipt;
  }, []);

  useLayoutEffect(() => {
    const active = current.current;
    if (active && active.pathname !== pathname) detach(active.command);
  }, [pathname, detach]);

  const isLocked = useCallback(() => current.current !== null, []);
  async function reconcile() {
    const active = current.current;
    if (!active?.detached || active.busy || active.evidence || signal.aborted) return;
    const attempt = new AbortController();
    const recovery = { ...active, attempt, busy: true, error: false };
    publish(recovery);
    const requestSignal = AbortSignal.any([signal, attempt.signal, AbortSignal.timeout(30_000)]);
    const request = bindProtectedRequest(recovery.session, signal);
    try {
      const path = recovery.command.path;
      const evidence = recovery.recoverGuarded ? await recovery.recoverGuarded(request, requestSignal) :
        path === "/api/appointments" ? await recoverBooking(recovery, request, requestSignal) :
        path === "/api/intake/routine" ? await recoverRoutineIntake(recovery, request, requestSignal) :
        path.startsWith("/api/patients") ? await recoverPatient(recovery, request, requestSignal) : null;
      if (!evidence) throw new ApiError(503, "UNAVAILABLE");
      requestSignal.throwIfAborted();
      if (current.current === recovery) publish({ ...recovery, busy: false, evidence });
    } catch (error) {
      if (current.current !== recovery || signal.aborted || attempt.signal.aborted) return;
      // Definitive identity/authorization denial on the detached
      // pre-replay path clears the pending command; it is never a
      // retryable unknown outcome against retained protected state.
      const definitive = isDeniedTargetError(error) ||
        (error instanceof ApiError && [401, 403, 404].includes(error.status));
      if (definitive) clear();
      else publish({ ...recovery, busy: false, error: true });
    }
  }

  function acknowledge() {
    if (!current.current?.evidence || signal.aborted) return;
    clear();
    setGeneration(previous => previous + 1);
  }

  return { locked: pending !== null, pending, generation, isLocked, begin, finish, detach, rememberReceipt, reconcile, acknowledge };
}

export type RecoveryControl = Pick<ReturnType<typeof useCommandRecovery>, "locked" | "isLocked" | "begin" | "finish" | "detach" | "rememberReceipt">;

function Evidence({ evidence }: { evidence: RecoveryEvidence }) {
  const t = useTranslations("shell");
  const fields = useTranslations("patientForm");
  const patientDetail = useTranslations("patientDetail");
  const history = useTranslations("patientHistory");
  const queue = useTranslations("queue");
  const visit = useTranslations("visit");
  const locale = useLocale();
  if (evidence.kind === "queue") return <dl>
    <div><dt>{queue("recoveryDate")}</dt><dd>{formatCairoDate(evidence.date, locale)}</dd></div>
    <div><dt>{queue("recoveryLane")}</dt><dd>{queue(evidence.lane === "MAIN" ? "mainLane" : "emergencyLane")}</dd></div>
    <div><dt>{queue("recoveryRevision")}</dt><dd>{evidence.queueDayRevision}</dd></div>
    {evidence.visitId && <div><dt>{queue("recoveryVisit")}</dt><dd><bdi dir="ltr">{evidence.visitId}</bdi></dd></div>}
    {evidence.committed && <div><dt>{queue("recoveryCommitted")}</dt>
      <dd>{queue(evidence.committed.paused ? "paused" : "open")} · {queue("controlRevision")} {evidence.committed.control_revision}</dd></div>}
    {evidence.committed && evidence.current && evidence.current.control_revision !== evidence.committed.control_revision &&
      <div><dt>{queue("recoveryCurrentState")}</dt>
        <dd>{queue(evidence.current.paused ? "paused" : "open")} · {queue("controlRevision")} {evidence.current.control_revision}</dd></div>}
  </dl>;
  if (evidence.kind === "visit" || evidence.kind === "extension-historical") return <dl>
    {evidence.kind === "extension-historical" &&
      <p role="status">{visit("extensionHistoricalSettled")}</p>}
    <div><dt>{visit("status")}</dt>
      <dd>{visit.has("values." + evidence.status) ? visit("values." + evidence.status) : evidence.status}</dd></div>
    <div><dt>{visit("serviceDate")}</dt><dd>{formatCairoDate(evidence.serviceDate, locale)}</dd></div>
  </dl>;
  if (evidence.kind === "booking") return <ServiceSnapshot receipt={evidence.receipt} />;
  if (evidence.kind === "appointment") return <dl>
    <div><dt>{history("appointmentId")}</dt><dd><bdi dir="ltr">{evidence.detail.id}</bdi></dd></div>
    <div><dt>{history("status")}</dt><dd>{history.has("values." + evidence.detail.status)
      ? history("values." + evidence.detail.status) : history("unknownValue")}</dd></div>
    <div><dt>{history("date")}</dt><dd><bdi dir="ltr">{evidence.detail.service_date}</bdi></dd></div>
    <div><dt>{history("number")}</dt><dd>{evidence.detail.number}</dd></div>
  </dl>;
  const { patient } = evidence;
  const display = (value: unknown) => Array.isArray(value) ? value.join(" ") : value == null ? fields("notRecorded") : String(value);
  return <div>
    <p><bdi dir="auto">{patient.name_parts.join(" ")}</bdi> · <bdi dir="ltr">{patient.id}</bdi></p>
    {evidence.kind === "current" && <>
      <p>{t(evidence.patient.archived ? "recoveryArchived" : "recoveryActive")}</p>
      {evidence.requestedArchived !== undefined && <p>{t("recoveryIntended")}: {patientDetail(evidence.requestedArchived ? "archived" : "active")}</p>}
      <p>{t(evidence.differs ? "recoveryDifferent" : "recoveryMatched")}</p>
      {evidence.comparisons.map(({ field, intended, current }) => <dl key={field}>
        <dt>{fields(field)}</dt>
        <dd>{t("recoveryIntended")}: <bdi dir={field === "phone_raw" && intended != null ? "ltr" : "auto"}>{display(intended)}</bdi></dd>
        <dd>{t("recoveryCurrent")}: <bdi dir={field === "phone_raw" && current != null ? "ltr" : "auto"}>{display(current)}</bdi></dd>
      </dl>)}
    </>}
  </div>;
}

export function RecoveryNotice({ recovery, notice }: { recovery: ReturnType<typeof useCommandRecovery>; notice: RefObject<HTMLElement | null> }) {
  const t = useTranslations("shell");
  const pending = recovery.pending;
  if (!pending) return null;
  return <section ref={notice} tabIndex={-1} className={styles.recovery} aria-labelledby="recovery-heading">
    <h2 id="recovery-heading">{t("recoveryTitle")}</h2>
    <p role="status">{t(pending.evidence ? pending.evidence.kind === "current" ? "recoveryReviewed" : "recoveryConfirmed" : pending.detached ? "recoveryDetached" : "recoveryGuard")}</p>
    {pending.error && <p role="alert">{t("recoveryFailed")}</p>}
    {pending.evidence && <Evidence evidence={pending.evidence} />}
    {(pending.evidence || pending.detached) && <button className="button-primary" type="button" aria-disabled={pending.busy} onClick={() => {
      if (pending.busy) return;
      if (pending.evidence) recovery.acknowledge(); else void recovery.reconcile();
    }}>{t(pending.evidence ? "recoveryContinue" : pending.busy ? "recoveryBusy" : "recoveryRetry")}</button>}
  </section>;
}
