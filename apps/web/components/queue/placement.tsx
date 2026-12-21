"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import { useGuardedCommand } from "../appointments/guarded-command";
import {
  fetchLane, queueCommand, readLane, readPlacement,
  type PlacementProjection, type QueueEntry, type QueueLane,
} from "./queue-model";
import styles from "./queue.module.css";
import { RetryUnknown } from "./lanes";

type Collected = { revision: number; routine: QueueEntry[]; total: number };

export function PlacementPanel({ date, onClose, onDone }: {
  date: string; onClose: () => void; onDone: (result: "confirmed" | "conflict") => void;
}) {
  const t = useTranslations("queue");
  const { request, signal, recovery } = useProtectedSession();
  const guarded = useGuardedCommand<PlacementProjection>();
  const [collected, setCollected] = useState<Collected | null>(null);
  const [rows, setRows] = useState<QueueEntry[]>([]);
  const [baseline, setBaseline] = useState("");
  const [reason, setReason] = useState("");
  const [phase, setPhase] = useState<"loading" | "ready" | "error">("loading");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const scope = AbortSignal.any([signal, controller.signal]);
    async function load() {
      try {
        let result: Collected | null = null;
        for (let attempt = 0; attempt < 3 && !result; attempt++) {
          const first = await fetchLane(request, date, "MAIN", 0, scope);
          const revision = first.queue_day_revision;
          const pages: QueueLane[] = [first];
          let offset = first.entries.length;
          let stable = first.offset === 0;
          while (stable && offset < first.total_waiting) {
            const next = await fetchLane(request, date, "MAIN", offset, scope);
            if (next.queue_day_revision !== revision || next.total_waiting !== first.total_waiting ||
                next.offset !== offset || next.entries.length === 0) { stable = false; break; }
            pages.push(next);
            offset += next.entries.length;
          }
          if (!stable || offset < first.total_waiting) continue;
          const routine = pages.flatMap(page => page.entries).filter(entry => entry.classification === "ROUTINE");
          if (routine.some((entry, index) => entry.routine_rank !== index + 1)) continue;
          result = { revision, routine, total: first.total_waiting };
        }
        if (!result) throw new ApiError(409, "STALE_REVISION");
        scope.throwIfAborted();
        setCollected(result);
        setRows(result.routine);
        setBaseline(result.routine.map(entry => entry.queue_entry_id).join(","));
        setPhase("ready");
      } catch {
        if (!scope.aborted) setPhase("error");
      }
    }
    void load();
    return () => controller.abort();
  }, [date, request, signal]);

  useEffect(() => { heading.current?.focus(); }, []);

  function move(index: number, delta: number) {
    if (recovery.isLocked() || !collected) return;
    const target = index + delta;
    if (target < 0 || target >= rows.length) return;
    setRows(previous => {
      const next = [...previous];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  function save() {
    if (!collected || recovery.isLocked() || guarded.pending) return;
    const command = queueCommand("/api/queue/placement", {
      date,
      entries: rows.map(entry => ({
        queue_entry_id: entry.queue_entry_id,
        expected_queue_entry_revision: entry.queue_entry_revision,
      })),
      expected_queue_day_revision: collected.revision,
      reason: reason.trim(),
    });
    void guarded.send(command, {
      validate: readPlacement,
      verify: async (receipt, scope, protectedRequest) => {
        const lane = await fetchLane(protectedRequest, date, "MAIN", 0, scope);
        if (lane.queue_day_revision < receipt.queue_day_revision) throw new ApiError(409, "STALE_REVISION");
        return { kind: "queue", date, lane: "MAIN", queueDayRevision: lane.queue_day_revision };
      },
      reconcile: async (scope, protectedRequest) => {
        await fetchLane(protectedRequest, date, "MAIN", 0, scope);
      },
      onConfirmed: () => onDone("confirmed"),
      onConflict: () => onDone("conflict"),
      onDefinitiveError: () => setPhase("error"),
    });
  }

  const changed = rows.map(entry => entry.queue_entry_id).join(",") !== baseline;
  return <section className={styles.panel} aria-labelledby="placement-title">
    <div className={styles.panelHeading}>
      <h2 id="placement-title" ref={heading} tabIndex={-1}>{t("placeTitle")}</h2>
      <button type="button" className="button-secondary" disabled={recovery.locked}
        onClick={onClose}>{t("close")}</button>
    </div>
    <p className={styles.muted}>{t("placeIntro")}</p>
    {phase === "loading" && <p role="status">{t("loading")}</p>}
    {phase === "error" && <p role="alert" className={styles.error}>{t("errorRefresh")}</p>}
    {phase === "ready" && collected && <>
      <ol className={styles.placementList}>
        {rows.map((entry, index) => <li key={entry.queue_entry_id} className={styles.placementRow}>
          <span className={styles.placementRank}>{index + 1}</span>
          <strong dir="auto">{entry.patient_name}</strong>
          <span>{t("bookingNumber")} <span className={styles.numeric}>{entry.booking_number}</span></span>
          <span>{t("routineRank")} <span className={styles.numeric}>{entry.routine_rank}</span></span>
          <span className={styles.actions}>
            <button type="button" className="button-secondary" aria-label={t("moveUpNamed", { name: entry.patient_name })}
              disabled={recovery.locked || index === 0} onClick={() => move(index, -1)}>{t("moveUp")}</button>
            <button type="button" className="button-secondary" aria-label={t("moveDownNamed", { name: entry.patient_name })}
              disabled={recovery.locked || index === rows.length - 1} onClick={() => move(index, 1)}>{t("moveDown")}</button>
          </span>
        </li>)}
      </ol>
      <label className={styles.field}><span>{t("reason")}</span>
        <textarea required maxLength={512} value={reason} disabled={recovery.locked}
          onChange={event => { if (!recovery.isLocked()) setReason(event.target.value); }} />
      </label>
      <div className={styles.actions}>
        <button type="button" className="button-primary"
          disabled={recovery.locked || guarded.pending || !changed || !reason.trim()}
          onClick={save}>{guarded.pending ? t("saving") : t("savePlacement")}</button>
      </div>
      {!changed && <p className={styles.muted}>{t("placeUnchanged")}</p>}
      {guarded.unknown && <RetryUnknown
        onRetry={() => guarded.unknown && guarded.reconcile(guarded.unknown)} />}
    </>}
  </section>;
}
