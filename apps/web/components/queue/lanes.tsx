"use client";

import { useTranslations } from "next-intl";
import type { QueueEntry, QueueLane } from "./queue-model";
import styles from "./queue.module.css";

type LaneSectionProps = {
  lane: QueueLane;
  locked: boolean;
  canAdmit: boolean;
  canPlace: boolean;
  canDoctor: boolean;
  onAdmit: (entry: QueueEntry, opener: HTMLElement) => void;
  onDoctor: (entry: QueueEntry, opener: HTMLElement) => void;
  onPlace: (opener: HTMLElement) => void;
};

export function LaneSection({
  lane, locked, canAdmit, canPlace, canDoctor, onAdmit, onDoctor, onPlace,
}: LaneSectionProps) {
  const t = useTranslations("queue");
  const label = (value: string) =>
    t.has(`values.${value}`) ? t(`values.${value}`) : value;
  return <section className={styles.lane} aria-labelledby={`lane-${lane.lane}`}>
    <header className={styles.laneHeader}>
      <h2 id={`lane-${lane.lane}`}>
        {t(lane.lane === "MAIN" ? "mainLane" : "emergencyLane")}
      </h2>
      <p>{t("waitingCount", { count: lane.total_waiting })} · {t("queueRevision")} <span className={styles.numeric}>{lane.queue_day_revision}</span></p>
      {lane.lane === "MAIN" && canPlace &&
        <button type="button" className="button-secondary" disabled={locked}
          onClick={event => onPlace(event.currentTarget)}>{t("place")}</button>}
    </header>
    {lane.entries.length === 0
      ? <p className={styles.muted}>{t("emptyLane")}</p>
      : <ol className={styles.entries}>
        {lane.entries.map(entry => <li key={entry.queue_entry_id} className={styles.entry}>
          <div className={styles.entryIdentity}>
            <span className={styles.position}>{t("position")} <span className={styles.numeric}>{entry.position}</span></span>
            <strong dir="auto">{entry.patient_name}</strong>
            {entry.patient_archived && <span className={styles.badge}>{t("archived")}</span>}
            {entry.position === 1 && <span className={styles.badgeHead}>{t("head")}</span>}
            <span>{t("bookingNumber")} <span className={styles.numeric}>{entry.booking_number}</span></span>
            {entry.routine_rank !== null &&
              <span>{t("routineRank")} <span className={styles.numeric}>{entry.routine_rank}</span></span>}
            <span>{label(entry.classification)} · {label(entry.service_type)}</span>
          </div>
          <div className={styles.actions}>
            <button type="button" className="button-primary" disabled={locked || !canAdmit}
              onClick={event => onAdmit(entry, event.currentTarget)}>{t("admit")}</button>
            {canDoctor && <button type="button" className="button-secondary" disabled={locked}
              onClick={event => onDoctor(entry, event.currentTarget)}>{t("doctorControls")}</button>}
          </div>
        </li>)}
      </ol>}
  </section>;
}

export function ControlsSummary({ lane }: { lane: QueueLane }) {
  const t = useTranslations("queue");
  const label = (value: string) =>
    t.has(`values.${value}`) ? t(`values.${value}`) : value;
  return <dl className={styles.controls}>
    <div className={styles.control}><dt>{t("admissionState")}</dt>
      <dd>{lane.paused ? t("paused") : t("open")}</dd></div>
    <div className={styles.control}><dt>{t("admissionMode")}</dt>
      <dd>{label(lane.admission_mode)}</dd></div>
    <div className={styles.control}><dt>{t("capacity")}</dt>
      <dd><span className={styles.numeric}>{lane.active_in_examination_count} / {lane.examination_capacity}</span></dd></div>
    <div className={styles.control}><dt>{t("controlRevision")}</dt>
      <dd className={styles.numeric}>{lane.control_revision}</dd></div>
    <div className={styles.control}><dt>{t("routineCursor")}</dt>
      <dd className={styles.numeric}>{lane.lane === "MAIN" ? lane.routine_cursor : 0}</dd></div>
  </dl>;
}

export function RoutineTurnNote({ lane }: { lane: QueueLane }) {
  const t = useTranslations("queue");
  if (lane.routine_order === null) return <p className={styles.muted}>{t("routineTurnNoDay")}</p>;
  return <p className={styles.muted}>{t("routineTurn", {
    order: t.has(`values.${lane.routine_order}`) ? t(`values.${lane.routine_order}`) : lane.routine_order,
    cursor: lane.routine_cursor,
    depth: lane.late_depth ?? 0,
  })}</p>;
}

export function RetryUnknown({ onRetry }: { onRetry: () => void }) {
  const t = useTranslations("queue");
  return <div className={styles.section}>
    <p role="alert" className={styles.error}>{t("unknownOutcome")}</p>
    <button type="button" className="button-secondary" onClick={onRetry}>{t("retryUnknown")}</button>
  </div>;
}
