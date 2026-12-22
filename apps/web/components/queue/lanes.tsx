"use client";

import { useLocale, useTranslations } from "next-intl";
import { cairoToday } from "../appointments/calendar";
import { formatCairoDate } from "../../lib/format";
import type { QueueEntry, QueueLane } from "./queue-model";
import { missedTurn } from "./missed-turn";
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
  const locale = useLocale();
  const label = (value: string) =>
    t.has(`values.${value}`) ? t(`values.${value}`) : value;
  const dated = formatCairoDate(lane.service_date, locale);
  const carryOver = lane.entries.length > 0 && lane.service_date < cairoToday();
  return <section className={styles.lane} aria-labelledby={`lane-${lane.lane}`}>
    <header className={styles.laneHeader}>
      <h2 id={`lane-${lane.lane}`}>
        {t(lane.lane === "MAIN" ? "mainLane" : "emergencyLane")}
      </h2>
      <p>{t("date")} <bdi>{dated}</bdi> · {t("waitingCount", { count: lane.total_waiting })} · {t("queueRevision")} <span className={styles.numeric}>{lane.queue_day_revision}</span></p>
      {carryOver && <p className={styles.badge}>{t("carryOver", { date: dated })}</p>}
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
            <span>{t("status")} {label(entry.status)}</span>
            <span>{t("bookingNumber")} <span className={styles.numeric}>{entry.booking_number}</span></span>
            {entry.routine_rank !== null &&
              <span>{t("routineRank")} <span className={styles.numeric}>{entry.routine_rank}</span></span>}
            {missedTurn(entry, lane) &&
              <span className={styles.badge} title={t("missedTurnDetail", { cursor: lane.routine_cursor })}>{t("missedTurn")}</span>}
            <span>{label(entry.classification)} · {label(entry.service_type)}</span>
            <span>{t("originalDate")} <bdi>{formatCairoDate(entry.service_date, locale)}</bdi></span>
          </div>
          <div className={styles.actions}>
            <button type="button" className="button-primary" disabled={locked || !canAdmit}
              aria-label={t("admitNamed", { name: entry.patient_name, lane: t(lane.lane === "MAIN" ? "mainLane" : "emergencyLane"), number: entry.booking_number })}
              onClick={event => onAdmit(entry, event.currentTarget)}>{t("admit")}</button>
            {canDoctor && <button type="button" className="button-secondary" disabled={locked}
              aria-label={t("doctorNamed", { name: entry.patient_name, lane: t(lane.lane === "MAIN" ? "mainLane" : "emergencyLane"), number: entry.booking_number })}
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
      <dd>{t("capacityValue", { active: lane.active_in_examination_count, capacity: lane.examination_capacity })}</dd></div>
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
