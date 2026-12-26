"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { useGuardedCommand } from "../appointments/guarded-command";
import { useProtectedSession } from "../clinic-shell";
import {
  fetchLane, fetchLaneSnapshot, queueCommand, readControl, readDiscovery, readIssuedConfirmation,
  readRevoke, sameControls, type ControlProjection, type Discovery, type IssuedConfirmation,
  type QueueEntry, type QueueLane, type RevokeProjection,
} from "./queue-model";
import { reconcileControl, type ControlReconciliation } from "./control-reconciliation";
import styles from "./queue.module.css";
import { RetryUnknown } from "./lanes";

const PAGE = 10;

export function DoctorControlsPanel({ lane, entry, stale, onClose, onRefresh }: {
  lane: QueueLane; entry: QueueEntry | null; stale: boolean; onClose: () => void;
  onRefresh: (result?: "confirmed" | "conflict") => void;
}) {
  const t = useTranslations("queue");
  const { request, signal, recovery } = useProtectedSession();
  const pauseCommand = useGuardedCommand<ControlProjection>();
  const issueCommand = useGuardedCommand<IssuedConfirmation>();
  const revokeCommand = useGuardedCommand<RevokeProjection>();
  const [discovery, setDiscovery] = useState<Discovery | null>(null);
  const [discoveryPhase, setDiscoveryPhase] = useState<"loading" | "ready" | "error">("loading");
  const [offset, setOffset] = useState(0);
  const [discoveryGeneration, setDiscoveryGeneration] = useState(0);
  const [revokeReason, setRevokeReason] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [issued, setIssued] = useState<IssuedConfirmation | null>(null);
  const [revokedId, setRevokedId] = useState<string | null>(null);
  const [commandError, setCommandError] = useState(false);
  const [pauseReconciliation, setPauseReconciliation] = useState<ControlReconciliation | null>(null);
  const panel = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pauseStatus = useRef<HTMLParagraphElement>(null);
  const issuedStatus = useRef<HTMLParagraphElement>(null);
  const revokedStatus = useRef<HTMLParagraphElement>(null);
  // Focus restoration is owed only when this panel's own command displaced
  // focus (the focused Pause button is disabled at command start, and the
  // focused Retry button unmounts on success). It is consumed once the
  // refreshed controls are ready, and only while focus still sits on body:
  // a user who has already moved elsewhere keeps their place.
  const displacedFocus = useRef(false);
  const displacedElement = useRef<Element | null>(null);
  const retryArmed = useRef(false);
  const pendingFocus = useRef<{ kind: "conflict" | "retry"; at: number } | null>(null);
  const busy = pauseCommand.pending || issueCommand.pending || revokeCommand.pending;
  // A selection is only actionable while its page is loaded and still current.
  const selectedItem = discoveryPhase === "ready"
    ? discovery?.items.find(item => item.id === selected) ?? null
    : null;

  useEffect(() => { heading.current?.focus(); }, []);

  useEffect(() => {
    const pending = pendingFocus.current;
    if (stale || !pending) return;
    pendingFocus.current = null;
    if (Date.now() - pending.at > 30_000) return;
    if (document.activeElement && document.activeElement !== document.body) return;
    // The committed result keeps focus only when Tab from it can still
    // reach a useful control inside the panel. When it is the last
    // tabbable element (no entry/revoke section after it), focus returns
    // to the heading instead so the keyboard path stays in the panel;
    // the result remains announced through its live region.
    const status = pauseStatus.current;
    const tabbableAfterStatus = !!status && !!panel.current &&
      [...panel.current.querySelectorAll<HTMLElement>(
        "button, input, select, textarea, a[href], [tabindex]")]
        .some(element => element.tabIndex >= 0 &&
          !(element as HTMLButtonElement).disabled &&
          !!(status.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING));
    const target = pending.kind === "retry" && status && tabbableAfterStatus
      ? status
      : heading.current;
    target?.focus();
  }, [stale, pauseReconciliation]);

  function captureDisplacement() {
    displacedFocus.current = !!panel.current?.contains(document.activeElement);
    displacedElement.current = displacedFocus.current ? document.activeElement : null;
  }

  // A user who deliberately moves focus while a command is pending or
  // unresolved has taken their place back: restoration for that command
  // is cancelled permanently, even if focus later falls back to body.
  // Focus landing on the command's own control (the Retry button on the
  // unknown-outcome Tab path) is not such a move.
  useEffect(() => {
    function cancelRestorationOnUserMove(event: FocusEvent) {
      if (!displacedFocus.current || event.target === displacedElement.current) return;
      displacedFocus.current = false;
      displacedElement.current = null;
      pendingFocus.current = null;
    }
    document.addEventListener("focusin", cancelRestorationOnUserMove);
    return () => document.removeEventListener("focusin", cancelRestorationOnUserMove);
  }, []);

  const loadDiscovery = useCallback(async (scope: AbortSignal, pageOffset: number) => {
    if (!entry) return;
    setDiscoveryPhase("loading");
    const query = new URLSearchParams({
      appointment_id: entry.appointment_id, date: lane.service_date, lane: lane.lane,
      limit: String(PAGE), offset: String(pageOffset),
    });
    try {
      const { data } = await request<ApiEnvelope<unknown>>(
        `/api/queue/admission-confirmations/revocable?${query}`, { signal: scope });
      scope.throwIfAborted();
      const page = readDiscovery(data, entry.appointment_id, lane.service_date, lane.lane);
      const lastOffset = page.total === 0 ? 0 : Math.floor((page.total - 1) / PAGE) * PAGE;
      // The requested page can become empty when the total shrinks; reload the last real page.
      if (page.offset > lastOffset || (page.items.length === 0 && page.offset > 0)) {
        setOffset(lastOffset);
        return;
      }
      setDiscovery(page);
      setDiscoveryPhase("ready");
    } catch {
      if (!scope.aborted) { setDiscovery(null); setDiscoveryPhase("error"); }
    }
  }, [entry, lane.service_date, lane.lane, request]);

  useEffect(() => {
    const controller = new AbortController();
    const scope = AbortSignal.any([signal, controller.signal]);
    void loadDiscovery(scope, offset);
    return () => controller.abort();
  }, [offset, discoveryGeneration, loadDiscovery, signal]);

  function verifyLane(scope: AbortSignal, protectedRequest: ReturnType<typeof useProtectedSession>["request"]) {
    return fetchLane(protectedRequest, lane.service_date, lane.lane, 0, scope)
      .then(fresh => ({ kind: "queue" as const, date: lane.service_date, lane: lane.lane, queueDayRevision: fresh.queue_day_revision }));
  }

  // Both lanes must agree before a lane-level control state is trusted.
  async function readMatchedLanes(
    scope: AbortSignal, protectedRequest: ReturnType<typeof useProtectedSession>["request"],
  ) {
    const [main, emergency] = await Promise.all([
      fetchLaneSnapshot(protectedRequest, lane.service_date, "MAIN", scope),
      fetchLaneSnapshot(protectedRequest, lane.service_date, "EMERGENCY", scope),
    ]);
    if (!sameControls(main, emergency)) throw new ApiError(409, "STALE_REVISION");
    return main;
  }

  function definitiveError(error: unknown) {
    if (error instanceof ApiError && error.status === 409) return;
    setCommandError(true);
    onRefresh();
  }

  function togglePause() {
    if (stale || recovery.isLocked() || busy) return;
    captureDisplacement();
    retryArmed.current = false;
    const requested = { paused: !lane.paused, control_revision: lane.control_revision };
    setPauseReconciliation(null);
    setCommandError(false);
    void pauseCommand.send(
      queueCommand("/api/queue/pause", {
        paused: requested.paused, expected_control_revision: requested.control_revision,
      }),
      {
        validate: readControl,
        verify: async (receipt, scope, protectedRequest) => {
          const main = await readMatchedLanes(scope, protectedRequest);
          const reconciled = reconcileControl(requested, receipt, main);
          if (!reconciled) throw new ApiError(409, "STALE_REVISION");
          setPauseReconciliation(reconciled);
          return {
            kind: "queue", date: lane.service_date, lane: lane.lane, queueDayRevision: main.queue_day_revision,
            committed: reconciled.committed, current: reconciled.current,
          };
        },
        reconcile: async (scope, protectedRequest) => { await readMatchedLanes(scope, protectedRequest); },
        onConfirmed: () => {
          if (retryArmed.current && displacedFocus.current) {
            pendingFocus.current = { kind: "retry", at: Date.now() };
          }
          retryArmed.current = false;
          onRefresh();
        },
        onConflict: () => {
          if (displacedFocus.current) {
            pendingFocus.current = { kind: "conflict", at: Date.now() };
          }
          retryArmed.current = false;
          onRefresh("conflict");
        },
        onDefinitiveError: definitiveError,
      });
  }

  function issue() {
    if (!entry || stale || recovery.isLocked() || busy) return;
    setCommandError(false);
    void issueCommand.send(
      queueCommand("/api/queue/admission-confirmations", {
        appointment_id: entry.appointment_id, patient_id: entry.patient_id,
        date: lane.service_date, lane: lane.lane,
        expected_appointment_revision: entry.appointment_revision,
        expected_queue_day_revision: lane.queue_day_revision,
        expected_control_revision: lane.control_revision,
        expected_capacity_revision: lane.capacity_policy_version,
        expected_admission_revision: lane.admission_policy_version,
      }),
      {
        validate: readIssuedConfirmation,
        verify: (receipt, scope, protectedRequest) => {
          if (receipt.expires_at === "") throw new Error("Invalid approval");
          return verifyLane(scope, protectedRequest);
        },
        reconcile: async (scope, protectedRequest) => { await fetchLane(protectedRequest, lane.service_date, lane.lane, 0, scope); },
        onConfirmed: receipt => {
          setIssued(receipt); setOffset(0); setSelected(null); setRevokeReason("");
          setDiscoveryGeneration(previous => previous + 1);
          onRefresh();
          requestAnimationFrame(() => issuedStatus.current?.focus());
        },
        onConflict: () => onRefresh("conflict"),
        onDefinitiveError: definitiveError,
      });
  }

  function revoke() {
    if (!selectedItem || !discovery || stale || recovery.isLocked() || busy || !revokeReason.trim()) return;
    setCommandError(false);
    setRevokedId(null);
    void revokeCommand.send(
      queueCommand(`/api/queue/admission-confirmations/${selectedItem.id}/revoke`, {
        expected_control_revision: discovery.control_revision,
        revoke_reason: revokeReason.trim(),
      }),
      {
        validate: readRevoke,
        verify: (receipt, scope, protectedRequest) => {
          if (receipt.control_revision < discovery.control_revision) throw new Error("Stale control");
          return verifyLane(scope, protectedRequest);
        },
        reconcile: async (scope, protectedRequest) => { await fetchLane(protectedRequest, lane.service_date, lane.lane, 0, scope); },
        onConfirmed: receipt => {
          setRevokeReason(""); setSelected(null);
          setRevokedId(receipt.id);
          setDiscoveryGeneration(previous => previous + 1);
          onRefresh();
          requestAnimationFrame(() => revokedStatus.current?.focus());
        },
        onConflict: () => onRefresh("conflict"),
        onDefinitiveError: error => {
          if (error instanceof ApiError && error.status === 409) return;
          setDiscoveryPhase("error");
        },
      });
  }

  return <section ref={panel} className={styles.panel} aria-labelledby="doctor-controls-title">
    <div className={styles.panelHeading}>
      <h2 id="doctor-controls-title" ref={heading} tabIndex={-1}>{t("doctorTitle")}</h2>
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={onClose}>{t("close")}</button>
    </div>
    <dl className={styles.controls}>
      {entry && <div className={styles.control}><dt>{t("patient")}</dt><dd dir="auto">{entry.patient_name}</dd></div>}
      <div className={styles.control}><dt>{t("admissionState")}</dt><dd>{lane.paused ? t("paused") : t("open")}</dd></div>
      <div className={styles.control}><dt>{t("controlRevision")}</dt><dd className={styles.numeric}>{lane.control_revision}</dd></div>
      <div className={styles.control}><dt>{t("capacity")}</dt><dd>{t("capacityValue", { active: lane.active_in_examination_count, capacity: lane.examination_capacity })}</dd></div>
    </dl>
    <div className={styles.actions}>
      <button type="button" className="button-secondary" disabled={recovery.locked || busy || stale} onClick={togglePause}>
        {lane.paused ? t("resume") : t("pause")}
      </button>
      {entry && <button type="button" className="button-secondary" disabled={recovery.locked || busy || stale} onClick={issue}>
        {t("issueApproval")}
      </button>}
    </div>
    {commandError && <p role="alert" className={styles.error}>{t("errorRefresh")}</p>}
    <p role="status" ref={pauseStatus} tabIndex={-1} className={pauseReconciliation ? styles.status : styles.visuallyHidden}>
      {pauseReconciliation && <>
        {t("recoveryCommitted")}: {pauseReconciliation.committed.paused ? t("paused") : t("open")} · {t("controlRevision")} <bdi dir="ltr" className={styles.numeric}>{pauseReconciliation.committed.control_revision}</bdi>
        {pauseReconciliation.current.control_revision !== pauseReconciliation.committed.control_revision &&
          <> · {t("recoveryCurrentState")}: {pauseReconciliation.current.paused ? t("paused") : t("open")} · {t("controlRevision")} <bdi dir="ltr" className={styles.numeric}>{pauseReconciliation.current.control_revision}</bdi></>}
      </>}
    </p>
    {pauseCommand.unknown && <RetryUnknown
      onRetry={() => {
        if (!pauseCommand.unknown) return;
        captureDisplacement();
        retryArmed.current = true;
        pauseCommand.reconcile(pauseCommand.unknown);
      }} />}
    {issueCommand.unknown && <RetryUnknown
      onRetry={() => issueCommand.unknown && issueCommand.reconcile(issueCommand.unknown)} />}
    {issued && <p role="status" ref={issuedStatus} tabIndex={-1} className={styles.status}>{t("approvalIssued")} <bdi dir="ltr" className={styles.numeric}>{issued.id}</bdi> · {t("approvalExpires")} <bdi dir="ltr">{issued.expires_at}</bdi></p>}
    {entry && <div className={styles.section}>
      <h3>{t("revokeTitle")}</h3>
      {revokedId && <p role="status" ref={revokedStatus} tabIndex={-1} className={styles.status}>{t("approvalRevoked")} <bdi dir="ltr" className={styles.numeric}>{revokedId}</bdi></p>}
      {discoveryPhase === "loading" && <p role="status">{t("loading")}</p>}
      {discoveryPhase === "error" && <p role="alert" className={styles.error}>{t("errorRefresh")}</p>}
      {discoveryPhase === "ready" && discovery && (discovery.items.length === 0
        ? <p className={styles.muted}>{t("noRevocable")}</p>
        : <ul className={styles.confirmationList}>
          {discovery.items.map(item => <li key={item.id} className={styles.confirmation}>
            <span><input type="radio" name="revocable" checked={selected === item.id}
              aria-label={t("approvalOption", { id: item.id })}
              disabled={recovery.locked || busy}
              onChange={() => setSelected(item.id)} /> <bdi dir="ltr" className={styles.numeric}>{item.id}</bdi></span>
            <span>{t("approvalExpires")} <bdi dir="ltr">{item.expires_at}</bdi></span>
          </li>)}
        </ul>)}
      {discovery && <div className={styles.pager}>
        <button type="button" className="button-secondary"
          disabled={recovery.locked || discoveryPhase === "loading" || offset === 0}
          onClick={() => { setSelected(null); setRevokeReason(""); setOffset(Math.max(0, offset - PAGE)); }}>{t("previous")}</button>
        <span>{offset + (discovery.items.length ? 1 : 0)}–{offset + discovery.items.length} / {discovery.total}</span>
        <button type="button" className="button-secondary"
          disabled={recovery.locked || discoveryPhase === "loading" || offset + PAGE >= discovery.total}
          onClick={() => { setSelected(null); setRevokeReason(""); setOffset(offset + PAGE); }}>{t("next")}</button>
      </div>}
      {selectedItem && <label className={styles.field}><span>{t("revokeReason")}</span>
        <input required maxLength={512} value={revokeReason} disabled={recovery.locked || busy}
          onChange={event => { if (!recovery.isLocked()) setRevokeReason(event.target.value); }} />
      </label>}
      <div className={styles.actions}>
        <button type="button" className="button-primary"
          disabled={recovery.locked || busy || stale || !selectedItem || !revokeReason.trim()}
          onClick={revoke}>{t("revoke")}</button>
      </div>
      {revokeCommand.unknown && <RetryUnknown
        onRetry={() => revokeCommand.unknown && revokeCommand.reconcile(revokeCommand.unknown)} />}
    </div>}
  </section>;
}
