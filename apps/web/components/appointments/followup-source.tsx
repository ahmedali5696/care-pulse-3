"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { ApiError, type ApiEnvelope } from "../../lib/api";
import { formatCairoDate } from "../../lib/format";
import { useProtectedSession } from "../clinic-shell";
import { validateQualification, type Qualification, type SourceChoice } from "./booking-model";
import styles from "./appointments.module.css";

type SourceCandidate = { id: string; patient_id: string; service_date: string; status: string; service_type: string; number: number };
type SourcePage = { items: SourceCandidate[]; next_cursor: string | null };
type SourceDetail = SourceCandidate & { followup_qualification: Qualification };
type SourceNotice = "sourceUnavailable" | "sourceBusy";
type Props = {
  patientId: string; serviceDate: string; disabled: boolean;
  onSource: (source: SourceChoice | null) => void;
};

export function FollowupSource({ patientId, serviceDate, disabled, onSource }: Props) {
  const t = useTranslations("booking");
  const locale = useLocale();
  const { signal, request, recovery } = useProtectedSession();
  const uid = useId();
  const [candidates, setCandidates] = useState<SourceCandidate[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [selected, setSelected] = useState("");
  const [source, setSource] = useState<SourceChoice | null>(null);
  const [listBusy, setListBusy] = useState(true);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [listError, setListError] = useState(false);
  const [previewError, setPreviewError] = useState<SourceNotice | null>(null);
  const listRequest = useRef<AbortController | null>(null);
  const previewRequest = useRef<AbortController | null>(null);

  const loadSources = useCallback(async (next: string | null) => {
    listRequest.current?.abort();
    const controller = new AbortController();
    listRequest.current = controller;
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    setListBusy(true); setListError(false);
    try {
      const query = new URLSearchParams({ patient_id: patientId, status: "Completed", limit: "25" });
      if (next) query.set("cursor", next);
      const { data: page } = await request<ApiEnvelope<SourcePage>>("/api/appointments?" + query, { signal: requestSignal });
      requestSignal.throwIfAborted();
      if (!Array.isArray(page.items) || (page.next_cursor !== null && typeof page.next_cursor !== "string")) throw new ApiError(503, "UNAVAILABLE");
      const examinations = page.items.filter(candidate => candidate.patient_id === patientId &&
        candidate.status === "Completed" && candidate.service_type === "NEW_EXAMINATION");
      setCandidates(previous => next ? [...previous, ...examinations] : examinations);
      setCursor(page.next_cursor);
    } catch {
      if (!controller.signal.aborted && !signal.aborted) setListError(true);
    } finally {
      if (listRequest.current === controller && !controller.signal.aborted && !signal.aborted) {
        listRequest.current = null; setListBusy(false);
      }
    }
  }, [patientId, signal, request]);

  async function preview(appointmentId: string) {
    if (recovery.isLocked()) return;
    previewRequest.current?.abort();
    setSelected(appointmentId); setSource(null); onSource(null); setPreviewError(null);
    if (!appointmentId) { setPreviewBusy(false); return; }
    const controller = new AbortController();
    previewRequest.current = controller;
    const requestSignal = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(15_000)]);
    setPreviewBusy(true);
    try {
      const query = new URLSearchParams({ intended_service_date: serviceDate });
      const { data: detail } = await request<ApiEnvelope<SourceDetail>>("/api/appointments/" + appointmentId + "?" + query, { signal: requestSignal });
      requestSignal.throwIfAborted();
      if (detail.id !== appointmentId || detail.patient_id !== patientId || detail.status !== "Completed" ||
          detail.service_type !== "NEW_EXAMINATION") throw new ApiError(503, "UNAVAILABLE");
      const choice = { appointmentId, qualification: validateQualification(detail.followup_qualification, patientId, serviceDate) };
      setSource(choice); onSource(choice);
    } catch (error) {
      if (!controller.signal.aborted && !signal.aborted) setPreviewError(error instanceof ApiError && error.status === 409 ? "sourceBusy" : "sourceUnavailable");
    } finally {
      if (previewRequest.current === controller && !controller.signal.aborted && !signal.aborted) {
        previewRequest.current = null; setPreviewBusy(false);
      }
    }
  }

  useEffect(() => {
    void loadSources(null);
    return () => { listRequest.current?.abort(); previewRequest.current?.abort(); };
  }, [loadSources]);

  const control = source?.qualification.decision_control;
  return <section className={styles.section} aria-labelledby={uid + "-source"}>
    <h3 id={uid + "-source"}>{t("source")}</h3>
    <label className={styles.field}><span>{t("sourceSelect")}</span>
      <select value={selected} disabled={disabled || listBusy} onChange={event => void preview(event.target.value)}>
        <option value="">{t("sourceSelect")}</option>
        {candidates.map(candidate => <option key={candidate.id} value={candidate.id}>
          {formatCairoDate(candidate.service_date, locale)} · #{candidate.number}
        </option>)}
      </select>
    </label>
    {(listBusy || previewBusy) && <p role="status" className={styles.muted}>{t("sourceLoading")}</p>}
    {!listBusy && !listError && !candidates.length && !cursor && <p className={styles.muted}>{t("sourceEmpty")}</p>}
    {listError && <p role="alert" className={styles.error}>{t("sourceUnavailable")}</p>}
    {previewError && <p role="alert" className={styles.error}>{t(previewError)}</p>}
    <div className={styles.actions}>
      {cursor && <button type="button" className="button-secondary" disabled={disabled || listBusy} onClick={() => void loadSources(cursor)}>{t("sourceMore")}</button>}
      {listError && !cursor && <button type="button" className="button-secondary" disabled={disabled || listBusy} onClick={() => void loadSources(null)}>{t("refresh")}</button>}
      {previewError && selected && <button type="button" className="button-secondary" disabled={disabled || previewBusy} onClick={() => void preview(selected)}>{t("refresh")}</button>}
    </div>
    {source && <div>
      <p role="status" className={source.qualification.preferential_available ? styles.status : styles.muted}>
        {t(source.qualification.preferential_available ? "sourceEligible" : "sourceIneligible")}
      </p>
      {control?.completion_local_date && <p>{t("completionDate")}: {formatCairoDate(control.completion_local_date, locale)}</p>}
      {control?.deadline_date && <p>{t("deadline")}: {formatCairoDate(control.deadline_date, locale)}</p>}
      {!source.qualification.price_quote && <p role="alert" className={styles.error}>{t("sourceUnavailable")}</p>}
    </div>}
  </section>;
}
