"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { ApiError, apiRequest, isUnknownOutcome, type ApiEnvelope } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import type { ReadPatient } from "./patient-model";
import styles from "./patients.module.css";

type Props = {
  patient: ReadPatient;
  onSaved: (patient: ReadPatient) => void;
  onRefresh: () => Promise<ReadPatient | null>;
};
type Recovery = "conflict" | "unknown";
type Notice = "saved" | "invalid" | "unavailable" | "conflictRefreshed" | "unknownRefreshed" | "refreshRequired";

export function ArchiveAction({ patient, onSaved, onRefresh }: Props) {
  const t = useTranslations("patientLifecycle");
  const { signal: sessionSignal } = useProtectedSession();
  const request = useRef<AbortController | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [recovery, setRecovery] = useState<Recovery | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function refreshStatus(kind: Recovery, signal: AbortSignal) {
    setRecovery(kind);
    const fresh = await onRefresh();
    if (signal.aborted) return;
    if (!fresh || fresh.id !== patient.id) { setNotice("refreshRequired"); return; }
    if (fresh.archived !== patient.archived) setReason("");
    setRecovery(null);
    setNotice(kind === "conflict" ? "conflictRefreshed" : "unknownRefreshed");
  }

  async function run(operation: (signal: AbortSignal) => Promise<void>) {
    if (request.current || sessionSignal.aborted) return;
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any([controller.signal, sessionSignal]);
    setBusy(true);
    try { await operation(signal); }
    finally {
      if (request.current === controller) request.current = null;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function transition(signal: AbortSignal) {
    try {
      const action = patient.archived ? "unarchive" : "archive";
      const { data: saved } = await apiRequest<ApiEnvelope<ReadPatient>>(`/api/patients/${patient.id}/${action}`, {
        method: "POST", body: { reason: reason.trim(), expected_lifecycle_revision: patient.lifecycle_revision }, signal,
      });
      signal.throwIfAborted();
      if (saved.id !== patient.id || saved.archived === patient.archived || saved.lifecycle_revision !== patient.lifecycle_revision + 1) {
        throw new ApiError(503, "UNAVAILABLE");
      }
      setReason("");
      setNotice("saved");
      onSaved(saved);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 409) await refreshStatus("conflict", signal);
      else if (isUnknownOutcome(error)) await refreshStatus("unknown", signal);
      else setNotice(error instanceof ApiError && error.status === 422 ? "invalid" : "unavailable");
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (recovery || busy) return;
    if (!reason.trim() || [...reason].some(character => character.charCodeAt(0) < 32)) {
      setNotice("invalid"); return;
    }
    setNotice(null);
    void run(transition);
  }

  const positive = notice === "saved" || notice === "conflictRefreshed" || notice === "unknownRefreshed";
  return <section className={styles.section} aria-labelledby="patient-lifecycle-title">
    <h2 id="patient-lifecycle-title">{t("title")}</h2>
    <p className={styles.muted}>{t(patient.archived ? "restoreDescription" : "archiveDescription")}</p>
    {notice && <p className={positive ? styles.status : styles.error} role={positive ? "status" : "alert"}>{t(notice)}</p>}
    <form className={styles.fields} onSubmit={submit} aria-busy={busy}>
      <label className={`${styles.field} ${styles.full}`}><span>{t("reason")}</span>
        <input required autoComplete="off" value={reason} disabled={busy || !!recovery} onChange={event => setReason(event.target.value)} />
      </label>
      <div className={`${styles.actions} ${styles.full}`}>
        <button type="submit" className="button-secondary" disabled={busy || !!recovery || !reason.trim()}>{t(patient.archived ? "restore" : "archive")}</button>
        {recovery && <button type="button" className="button-secondary" disabled={busy} onClick={() => void run(signal => refreshStatus(recovery, signal))}>{t("refresh")}</button>}
      </div>
    </form>
  </section>;
}
