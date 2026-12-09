"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { ApiError, isUnknownOutcome, type ApiEnvelope, type RecoveryCommand } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import type { ReadPatient } from "./patient-model";
import styles from "./patients.module.css";

type Props = {
  patient: ReadPatient;
  onSaved: (patient: ReadPatient, signal: AbortSignal) => void;
  onRefresh: (signal: AbortSignal) => Promise<ReadPatient | null>;
};
type Recovery = "conflict" | "unknown";
type Notice = "saved" | "invalid" | "unavailable" | "conflictRefreshed" | "unknownRefreshed" | "refreshRequired";

export function ArchiveAction({ patient, onSaved, onRefresh }: Props) {
  const t = useTranslations("patientLifecycle");
  const { signal: sessionSignal, request: protectedRequest, recovery: recoveryControl } = useProtectedSession();
  const { begin, finish, detach, isLocked } = recoveryControl;
  const request = useRef<AbortController | null>(null);
  const activeCommand = useRef<RecoveryCommand | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [recovery, setRecovery] = useState<Recovery | null>(null);
  const reasonId = useId();
  const reasonField = useRef<HTMLInputElement>(null);
  useEffect(() => () => {
    request.current?.abort();
    if (activeCommand.current) detach(activeCommand.current);
  }, [detach]);
  useEffect(() => {
    if (notice === "invalid" && !busy) reasonField.current?.focus();
  }, [notice, busy]);

  function resolveCommand(command: RecoveryCommand) {
    finish(command);
    if (activeCommand.current === command) activeCommand.current = null;
  }

  async function refreshStatus(command: RecoveryCommand, kind: Recovery, signal: AbortSignal) {
    setRecovery(kind);
    const fresh = await onRefresh(signal);
    if (signal.aborted) return;
    const baseline = (command.body as { expected_lifecycle_revision: number }).expected_lifecycle_revision;
    if (!fresh || fresh.id !== patient.id || !Array.isArray(fresh.name_parts) || typeof fresh.archived !== "boolean" ||
        !Number.isSafeInteger(fresh.lifecycle_revision) || fresh.lifecycle_revision < baseline ||
        !Number.isSafeInteger(fresh.demographic_revision) || fresh.demographic_revision < patient.demographic_revision) {
      setNotice("refreshRequired"); return;
    }
    if (fresh.archived !== patient.archived) setReason("");
    setRecovery(null);
    setNotice(kind === "conflict" ? "conflictRefreshed" : "unknownRefreshed");
    resolveCommand(command);
    onSaved(fresh, signal);
  }

  async function run(command: RecoveryCommand, operation: (signal: AbortSignal) => Promise<void>) {
    if (request.current || sessionSignal.aborted) return;
    const commandSignal = begin(command);
    if (!commandSignal) return;
    activeCommand.current = command;
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any([controller.signal, sessionSignal, commandSignal]);
    setBusy(true);
    try { await operation(signal); }
    finally {
      if (request.current === controller) request.current = null;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function transition(command: RecoveryCommand, signal: AbortSignal) {
    try {
      const { data: saved } = await protectedRequest<ApiEnvelope<ReadPatient>>(command.path, {
        method: "POST", body: command.body, signal,
      });
      signal.throwIfAborted();
      if (!saved || saved.id !== patient.id || !Array.isArray(saved.name_parts) ||
          saved.archived !== !patient.archived || saved.lifecycle_revision !== patient.lifecycle_revision + 1 ||
          !Number.isSafeInteger(saved.demographic_revision) || saved.demographic_revision < patient.demographic_revision) {
        throw new ApiError(503, "UNAVAILABLE");
      }
      setReason("");
      setNotice("saved");
      resolveCommand(command);
      onSaved(saved, signal);
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 409) await refreshStatus(command, "conflict", signal);
      else if (!(error instanceof ApiError) || isUnknownOutcome(error)) await refreshStatus(command, "unknown", signal);
      else {
        resolveCommand(command);
        setNotice(error instanceof ApiError && error.status === 422 ? "invalid" : "unavailable");
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLocked() || recovery || busy) return;
    if (!reason.trim() || [...reason].some(character => character.charCodeAt(0) < 32)) {
      if (notice === "invalid") reasonField.current?.focus();
      setNotice("invalid"); return;
    }
    setNotice(null);
    const action = patient.archived ? "unarchive" : "archive";
    const command: RecoveryCommand = {
      path: `/api/patients/${patient.id}/${action}`, method: "POST",
      body: { reason: reason.trim(), expected_lifecycle_revision: patient.lifecycle_revision },
    };
    void run(command, signal => transition(command, signal));
  }

  const positive = notice === "saved" || notice === "conflictRefreshed" || notice === "unknownRefreshed";
  return <section className={styles.section} aria-labelledby="patient-lifecycle-title">
    <h2 id="patient-lifecycle-title">{t("title")}</h2>
    <p className={styles.muted}>{t(patient.archived ? "restoreDescription" : "archiveDescription")}</p>
    <p>{t("target")}: <bdi>{patient.name_parts.join(" ")}</bdi> · <bdi dir="ltr" className={styles.numeric}>{patient.id}</bdi></p>
    <p role="status" className={!notice || notice === "invalid" ? styles.quietStatus : positive ? styles.status : styles.error}>{notice && notice !== "invalid" ? t(notice) : ""}</p>
    <form className={styles.fields} onSubmit={submit} noValidate aria-busy={busy}>
      <div className={`${styles.field} ${styles.full}`}>
        <label htmlFor={reasonId}>{t("reason")}</label>
        <input id={reasonId} ref={reasonField} required dir="auto" autoComplete="off" value={reason} aria-invalid={notice === "invalid"}
          aria-describedby={reasonId + "-guidance" + (notice === "invalid" ? " " + reasonId + "-error" : "")}
          disabled={recoveryControl.locked || busy || !!recovery} onChange={event => { if (!isLocked()) {
            setReason(event.target.value);
            if (notice === "invalid") setNotice(null);
          } }} />
        <p id={reasonId + "-guidance"} className={styles.muted}>{t("reasonGuidance")}</p>
        {notice === "invalid" && <p id={reasonId + "-error"} className={styles.error}>{t("invalid")}</p>}
      </div>
      <div className={`${styles.actions} ${styles.full}`}>
        <button type="submit" className="button-secondary" disabled={recoveryControl.locked || busy || !!recovery}>{t(patient.archived ? "restore" : "archive")}</button>
        {recovery && <button type="button" className="button-secondary" disabled={busy} onClick={() => {
          const command = activeCommand.current;
          if (command) void run(command, signal => refreshStatus(command, recovery, signal));
        }}>{t("refresh")}</button>}
      </div>
    </form>
  </section>;
}
