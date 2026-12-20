"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { useProtectedSession } from "../../../components/clinic-shell";
import { SlotPicker, cairoToday, type SlotSelection } from "../../../components/appointments/calendar";
import { IntakeForm, type IntakeMode } from "../../../components/appointments/intake-form";
import { PatientChooser } from "../../../components/appointments/patient-chooser";
import type { ReadPatient } from "../../../components/patients/patient-model";
import styles from "../../../components/appointments/appointments.module.css";

const modes: IntakeMode[] = ["checkin", "routine", "emergency", "urgent"];

export default function IntakePage() {
  const t = useTranslations("intake");
  const appointments = useTranslations("appointments");
  const { recovery, signal } = useProtectedSession();
  const [mode, setMode] = useState<IntakeMode>("checkin");
  const [patient, setPatient] = useState<ReadPatient | null>(null);
  const [selection, setSelection] = useState<SlotSelection | null>(null);
  const [date, setDate] = useState("");
  const [mounted, setMounted] = useState(false);
  const [refresh, setRefresh] = useState<{ generation: number; scope: AbortSignal }>({ generation: 0, scope: signal });
  const locked = recovery.locked;

  useEffect(() => {
    setDate(cairoToday());
    setMounted(true);
  }, []);

  function refreshFacts(scope: AbortSignal) {
    if (scope.aborted || signal.aborted) return;
    setSelection(null);
    setRefresh(previous => ({ generation: previous.generation + 1, scope }));
  }

  function choosePatient(next: ReadPatient | null) {
    if (recovery.isLocked()) return;
    setPatient(next);
    refreshFacts(signal);
  }

  function changeMode(next: IntakeMode) {
    if (recovery.isLocked()) return;
    setMode(next);
    refreshFacts(signal);
  }

  return <div className={styles.page}>
    <header className={styles.heading}>
      <div><h1>{t("title")}</h1><p className={styles.intro}>{t("intro")}</p></div>
    </header>
    {mounted && <div className={styles.composition}>
      <section className={styles.panel} aria-labelledby="intake-panel-title">
        <h2 id="intake-panel-title" hidden>{t("title")}</h2>
        <fieldset className={styles.slotList}>
          <legend>{t("mode")}</legend>
          {modes.map(candidate => <label className={styles.slot} key={candidate}>
            <input type="radio" name="intake-mode" disabled={locked}
              checked={mode === candidate} onChange={() => changeMode(candidate)} />
            <span>{t(candidate)}</span>
          </label>)}
        </fieldset>
        <label className={styles.field}><span>{t("date")}</span>
          <input type="date" dir="ltr" required disabled={locked} value={date}
            aria-describedby={date ? "intake-cairo-day" : undefined}
            onChange={event => {
              const value = event.currentTarget.value;
              if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || recovery.isLocked()) return;
              setDate(value);
              refreshFacts(signal);
            }} />
        </label>
        {date && <p id="intake-cairo-day" className={styles.muted}>{appointments("cairoDay", { date })}</p>}
        <PatientChooser patient={patient} locked={locked} onPatient={choosePatient} />
        {(mode === "routine" || mode === "urgent") && <SlotPicker date={date}
          generation={refresh.generation} refreshScope={refresh.scope}
          selection={selection} locked={locked}
          onSelect={next => { if (!recovery.isLocked()) setSelection(next); }}
          onRefresh={() => { if (!recovery.isLocked()) refreshFacts(signal); }} />}
        <IntakeForm key={mode + ":" + (patient?.id ?? "none")} mode={mode} patient={patient}
          selection={selection} date={date}
          generation={refresh.generation} refreshScope={refresh.scope}
          onRefreshFacts={refreshFacts} onNextIntake={() => choosePatient(null)} />
      </section>
    </div>}
  </div>;
}
