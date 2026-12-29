"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { useProtectedSession } from "../../../../components/clinic-shell";
import { ArchiveAction } from "../../../../components/patients/archive-action";
import { PatientHistory } from "../../../../components/patients/history";
import { PatientForm } from "../../../../components/patients/patient-form";
import type { ReadPatient } from "../../../../components/patients/patient-model";
import styles from "../../../../components/patients/patients.module.css";
import { ApiError, type ApiEnvelope } from "../../../../lib/api";
import { formatCairoDate } from "../../../../lib/format";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function usePatient(id: string) {
  const { signal: sessionSignal, request: protectedRequest, recovery } = useProtectedSession();
  const { isLocked } = recovery;
  const request = useRef<AbortController | null>(null);
  const [patient, setPatient] = useState<ReadPatient | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "unavailable">("loading");

  const refreshPatient = useCallback(async (commandSignal?: AbortSignal) => {
    if (sessionSignal.aborted || commandSignal?.aborted || (!commandSignal && isLocked())) return null;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any(commandSignal ? [controller.signal, sessionSignal, commandSignal] : [controller.signal, sessionSignal, AbortSignal.timeout(15_000)]);
    if (!commandSignal) setPhase("loading");
    try {
      if (!UUID.test(id)) throw new ApiError(404, "UNAVAILABLE");
      const { data: fresh } = await protectedRequest<ApiEnvelope<ReadPatient>>(`/api/patients/${id}`, { signal });
      if (fresh.id.toLowerCase() !== id.toLowerCase()) throw new ApiError(404, "UNAVAILABLE");
      signal.throwIfAborted();
      if (!commandSignal && !isLocked()) {
        setPatient(fresh);
        setPhase("ready");
      }
      return fresh;
    } catch (error) {
      if (!controller.signal.aborted && !sessionSignal.aborted && !commandSignal && !isLocked()) {
        if (error instanceof ApiError && [401, 403, 404].includes(error.status)) setPatient(null);
        setPhase("unavailable");
      }
      return null;
    }
  }, [id, sessionSignal, protectedRequest, isLocked]);

  useEffect(() => {
    void refreshPatient();
    return () => request.current?.abort();
  }, [refreshPatient]);

  function acceptSavedPatient(saved: ReadPatient, commandSignal: AbortSignal) {
    if (sessionSignal.aborted || commandSignal.aborted || saved.id.toLowerCase() !== id.toLowerCase()) return;
    request.current?.abort();
    setPatient(previous => previous && (saved.demographic_revision < previous.demographic_revision || saved.lifecycle_revision < previous.lifecycle_revision) ? previous : saved);
    setPhase("ready");
    void refreshPatient(commandSignal).then(fresh => {
      if (!fresh || commandSignal.aborted || sessionSignal.aborted || isLocked()) return;
      setPatient(previous => previous && (fresh.demographic_revision < previous.demographic_revision || fresh.lifecycle_revision < previous.lifecycle_revision) ? previous : fresh);
    });
  }

  return { patient, phase, refreshPatient, acceptSavedPatient };
}

function PatientIdentity({ patient }: { patient: ReadPatient }) {
  const t = useTranslations("patientDetail");
  const locale = useLocale();
  return <section className={styles.panel} aria-labelledby="patient-identity">
    <div className={styles.heading}>
      <h2 id="patient-identity"><bdi>{patient.name_parts.join(" ")}</bdi></h2>
      <span className={styles.status}>{t(patient.archived ? "archived" : "active")}</span>
    </div>
    <dl className={styles.details}>
      <div><dt>{t("phoneRaw")}</dt><dd className={styles.numeric}>{patient.phone_raw === null ? t("notRecorded") : <bdi dir="ltr">{patient.phone_raw}</bdi>}</dd></div>
      <div><dt>{t("phoneNormalized")}</dt><dd className={styles.numeric}>{patient.phone_normalized === null ? t("notRecorded") : <bdi dir="ltr">{patient.phone_normalized}</bdi>}</dd></div>
      <div><dt>{t("dateOfBirth")}</dt><dd>{patient.date_of_birth ? <time dateTime={patient.date_of_birth}>{formatCairoDate(patient.date_of_birth, locale)}</time> : t("notRecorded")}</dd></div>
      {patient.date_of_birth === null && <>
        <div><dt>{t("declaredAge")}</dt><dd className={styles.numeric}>{patient.declared_age === null ? t("notRecorded") : <bdi dir="ltr">{patient.declared_age}</bdi>}</dd></div>
        <div><dt>{t("ageReferenceDate")}</dt><dd>{patient.age_reference_date ? <time dateTime={patient.age_reference_date}>{formatCairoDate(patient.age_reference_date, locale)}</time> : t("notRecorded")}</dd></div>
      </>}
      <div className={styles.full}><dt>{t("id")}</dt><dd className={styles.numeric}><bdi dir="ltr">{patient.id}</bdi></dd></div>
    </dl>
  </section>;
}

function ReadOnlyIntake({ patient }: { patient: ReadPatient }) {
  const t = useTranslations("patientDetail");
  const intake = ["preliminary_medical_history", "chronic_illnesses", "drug_allergies", "food_allergies", "prior_examination_notes", "preliminary_test_information"] as const;
  return <section className={styles.section} aria-labelledby="patient-intake">
    <h2 id="patient-intake">{t("intake")}</h2>
    <p className={styles.status}>{t("readOnlyArchived")}</p>
    <dl className={styles.details}>
      {intake.map(field => <div key={field}><dt>{t(field)}</dt><dd dir="auto">{patient[field] || t("notRecorded")}</dd></div>)}
    </dl>
  </section>;
}

function PatientDetail({ id }: { id: string }) {
  const t = useTranslations("patientDetail");
  const { session, recovery } = useProtectedSession();
  const { patient, phase, refreshPatient, acceptSavedPatient } = usePatient(id);
  const heading = useRef<HTMLHeadingElement>(null);
  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1 ref={heading} tabIndex={-1}>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
      <Link href="/patients" prefetch={false} className="button-secondary" aria-disabled={recovery.locked} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }}>{t("back")}</Link>
    </header>
    <p role="status" className={phase === "loading" ? styles.status : phase === "unavailable" ? styles.error : styles.quietStatus}>
      {phase === "loading" ? t("loading") : phase === "unavailable" ? t("unavailable") : ""}
    </p>
    {phase === "unavailable" && <div>
      <button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => { if (!recovery.isLocked()) { heading.current?.focus(); void refreshPatient(); } }}>{t("retry")}</button>
    </div>}
    {patient && <div hidden={phase !== "ready"}>
      <div className={styles.page}>
        <PatientIdentity patient={patient} />
        <div><button type="button" className="button-secondary" disabled={recovery.locked} onClick={() => {
          if (!recovery.isLocked()) document.getElementById("patient-history-title")?.focus();
        }}>{t("openHistory")}</button></div>
        {patient.archived && session.role !== "DOCTOR_OWNER"
          ? <ReadOnlyIntake patient={patient} />
          : <PatientForm patient={patient} onSaved={acceptSavedPatient} onRefresh={refreshPatient} />}
        <ArchiveAction patient={patient} onSaved={acceptSavedPatient} onRefresh={refreshPatient} />
        <PatientHistory key={`${patient.id}:${patient.lifecycle_revision}`} patientId={patient.id} patientName={patient.name_parts.join(" ")} />
      </div>
    </div>}
  </div>;
}

export default function PatientDetailPage() {
  const { id } = useParams<{ id: string }>();
  return <PatientDetail key={id} id={id} />;
}
