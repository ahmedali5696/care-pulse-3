"use client";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { ApiError, createCommand, isUnknownOutcome, type ApiEnvelope, type RecoveryCommand } from "../../lib/api";
import { useProtectedSession } from "../clinic-shell";
import type { PatientFields, ReadPatient } from "./patient-model";
import styles from "./patients.module.css";

const intakeFields = [
  "preliminary_medical_history", "chronic_illnesses", "drug_allergies",
  "food_allergies", "prior_examination_notes", "preliminary_test_information",
] as const;
const ageFields = ["date_of_birth", "declared_age", "age_reference_date"] as const;
const fieldNames = ["name_parts", "phone_raw", ...ageFields, ...intakeFields] as const;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
type FieldName = keyof PatientFields;
type FieldErrors = Partial<Record<FieldName, "required" | "invalidAge" | "futureDate" | "invalidText">>;
type AgeMode = "birth" | "declared";
type Notice = "invalid" | "denied" | "unavailable" | "throttled" | "conflict" |
  "review" | "unknownCreate" | "unknownEdit" | "matched" | "saved" | "noChanges";

function fieldsFrom(patient?: ReadPatient): PatientFields {
  return {
    name_parts: patient?.name_parts ?? ["", "", ""],
    phone_raw: patient?.phone_raw ?? null,
    date_of_birth: patient?.date_of_birth ?? null,
    declared_age: patient?.declared_age ?? null,
    age_reference_date: patient?.age_reference_date ?? null,
    preliminary_medical_history: patient?.preliminary_medical_history ?? null,
    chronic_illnesses: patient?.chronic_illnesses ?? null,
    drug_allergies: patient?.drug_allergies ?? null,
    food_allergies: patient?.food_allergies ?? null,
    prior_examination_notes: patient?.prior_examination_notes ?? null,
    preliminary_test_information: patient?.preliminary_test_information ?? null,
  };
}

function sameField(left: PatientFields[FieldName], right: PatientFields[FieldName]) {
  return JSON.stringify(left) === JSON.stringify(right);
}

function editedFields(draft: PatientFields, baseline: PatientFields): Partial<PatientFields> {
  const changes = Object.fromEntries(fieldNames.filter(field => !sameField(draft[field], baseline[field]))
    .map(field => [field, draft[field]])) as Partial<PatientFields>;
  // Switching evidence must explicitly clear incompatible values.
  if ((draft.date_of_birth !== null) !== (baseline.date_of_birth !== null)) {
    for (const field of ageFields) changes[field] = draft[field];
  }
  return changes;
}

function rebaseDraft(draft: PatientFields, previous: ReadPatient, fresh: ReadPatient): PatientFields {
  const changes = editedFields(draft, previous);
  // A concurrent evidence-mode switch requires the original evidence group to stay coherent.
  if (evidenceMode(previous) !== evidenceMode(fresh) && ageFields.some(field => Object.hasOwn(changes, field))) {
    for (const field of ageFields) changes[field] = draft[field];
  }
  return { ...fieldsFrom(fresh), ...changes };
}

function invalidText(content: string) {
  return /[\u0000\uD800-\uDFFF]/u.test(content);
}

function validationErrors(draft: PatientFields, mode: AgeMode): FieldErrors {
  const errors: FieldErrors = {};
  if (draft.name_parts.some(part => !part.trim())) errors.name_parts = "required";
  else if (draft.name_parts.some(invalidText)) errors.name_parts = "invalidText";
  for (const field of ["phone_raw", ...intakeFields] as const) {
    if (draft[field] !== null && invalidText(draft[field])) errors[field] = "invalidText";
  }
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const today = ["year", "month", "day"].map(kind => parts.find(part => part.type === kind)?.value).join("-");
  if (mode === "birth") {
    if (!draft.date_of_birth) errors.date_of_birth = "required";
    else if (draft.date_of_birth > today) errors.date_of_birth = "futureDate";
  } else {
    if (!draft.declared_age) errors.declared_age = "required";
    else if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(draft.declared_age)) errors.declared_age = "invalidAge";
    if (!draft.age_reference_date) errors.age_reference_date = "required";
    else if (draft.age_reference_date > today) errors.age_reference_date = "futureDate";
  }
  return errors;
}

function noticeFor(error: unknown): Notice {
  if (error instanceof ApiError) {
    if (error.status === 422) return "invalid";
    if (error.status === 401 || error.status === 403 || error.status === 404) return "denied";
    if (error.status === 429) return "throttled";
    if (error.status === 409) return "conflict";
  }
  return "unavailable";
}

function evidenceMode(patient?: ReadPatient): AgeMode {
  return patient?.declared_age != null ? "declared" : "birth";
}

type PatientFormProps = {
  patient?: ReadPatient;
  onSaved: (patient: ReadPatient, signal: AbortSignal) => void;
  onRefresh?: (signal: AbortSignal) => Promise<ReadPatient | null>;
  onCancel?: () => void;
};

export function PatientForm({ patient, onSaved, onRefresh, onCancel }: PatientFormProps) {
  const t = useTranslations("patientForm");
  const { session, signal, request: protectedRequest, recovery } = useProtectedSession();
  const { begin, finish, detach, isLocked } = recovery;
  const uid = useId();
  const [mounted, setMounted] = useState(false);
  const [baseline, setBaseline] = useState(patient);
  const [draft, setDraft] = useState(() => fieldsFrom(patient));
  const [mode, setMode] = useState<AgeMode>(() => evidenceMode(patient));
  const inactiveAge = useRef<Pick<PatientFields, typeof ageFields[number]> | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [pending, setPending] = useState(false);
  const [receipt, setReceipt] = useState<RecoveryCommand | null>(null);
  const [refreshRequired, setRefreshRequired] = useState<"conflict" | "unknownEdit" | null>(null);
  const [reviewRequired, setReviewRequired] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const request = useRef<AbortController | null>(null);
  const activeCommand = useRef<RecoveryCommand | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const editable = !(patient?.archived || baseline?.archived) || session.role === "DOCTOR_OWNER";
  const path = baseline ? "/api/patients/" + baseline.id : "/api/patients";
  const changes = baseline ? editedFields(draft, baseline) : draft;

  useEffect(() => {
    setMounted(true);
    return () => {
      request.current?.abort();
      if (activeCommand.current) detach(activeCommand.current);
    };
  }, [detach]);

  useEffect(() => {
    if (notice !== "invalid") return;
    const first = fieldNames.find(field => errors[field]);
    const control = first ? form.current?.querySelector<HTMLElement>("[data-field='" + first + "'][aria-invalid='true']") : null;
    (control ?? summary.current)?.focus();
  }, [errors, notice]);

  function editField<K extends FieldName>(field: K, entered: PatientFields[K]) {
    if (isLocked()) return;
    setDraft(previous => ({ ...previous, [field]: entered }));
    setErrors(previous => ({ ...previous, [field]: undefined }));
    setConfirmed(false);
    if (!reviewRequired) setNotice(null);
  }

  function editName(index: number, entered: string) {
    const parts = [...draft.name_parts];
    if (index === 3 && entered === "") parts.splice(3);
    else parts[index] = entered;
    editField("name_parts", parts);
  }

  function switchEvidence(next: AgeMode) {
    if (isLocked() || next === mode) return;
    const restored = inactiveAge.current;
    inactiveAge.current = {
      date_of_birth: draft.date_of_birth,
      declared_age: draft.declared_age,
      age_reference_date: draft.age_reference_date,
    };
    setMode(next);
    setDraft(previous => ({ ...previous,
      date_of_birth: next === "birth" ? restored?.date_of_birth ?? null : null,
      declared_age: next === "declared" ? restored?.declared_age ?? null : null,
      age_reference_date: next === "declared" ? restored?.age_reference_date ?? null : null,
    }));
    setErrors({});
    setConfirmed(false);
    if (!reviewRequired) setNotice(null);
  }

  function acceptFresh(fresh: ReadPatient, previous: ReadPatient, reason: "conflict" | "unknownEdit") {
    const rebased = rebaseDraft(draft, previous, fresh);
    const stillEdited = Object.keys(editedFields(rebased, fresh)).length > 0;
    inactiveAge.current = null;
    setBaseline(fresh);
    setDraft(rebased);
    setMode(rebased.declared_age !== null || rebased.age_reference_date !== null ? "declared" : rebased.date_of_birth !== null ? "birth" : mode);
    setRefreshRequired(null);
    setReviewRequired(stillEdited);
    setConfirmed(false);
    setNotice(stillEdited ? "review" : reason === "unknownEdit" ? "matched" : "noChanges");
  }

  function resolveCommand(command: RecoveryCommand) {
    finish(command);
    if (activeCommand.current === command) activeCommand.current = null;
  }

  async function refreshCurrent(command: RecoveryCommand, previous: ReadPatient, reason: "conflict" | "unknownEdit", requestSignal: AbortSignal) {
    setRefreshRequired(reason);
    try {
      const fresh = onRefresh ? await onRefresh(requestSignal) : (await protectedRequest<ApiEnvelope<ReadPatient>>(command.path, { signal: requestSignal })).data;
      requestSignal.throwIfAborted();
      if (!fresh) throw new ApiError(503, "UNAVAILABLE");
      if (fresh.id !== previous.id || !Array.isArray(fresh.name_parts) || typeof fresh.archived !== "boolean" ||
          !Number.isSafeInteger(fresh.demographic_revision) || fresh.demographic_revision < previous.demographic_revision ||
          !Number.isSafeInteger(fresh.lifecycle_revision) || fresh.lifecycle_revision < previous.lifecycle_revision) {
        throw new ApiError(503, "UNAVAILABLE");
      }
      acceptFresh(fresh, previous, reason);
      resolveCommand(command);
      onSaved(fresh, requestSignal);
    } catch (error) {
      if (!requestSignal.aborted) setNotice(noticeFor(error));
    }
  }

  async function runRequest(command: RecoveryCommand, operation: (requestSignal: AbortSignal) => Promise<void>) {
    if (request.current || signal.aborted || !mounted || !editable) return;
    const commandSignal = begin(command);
    if (!commandSignal) return;
    activeCommand.current = command;
    const controller = new AbortController();
    request.current = controller;
    const requestSignal = AbortSignal.any([signal, controller.signal, commandSignal]);
    setPending(true);
    try {
      await operation(requestSignal);
    } finally {
      if (request.current === controller) {
        request.current = null;
        if (!requestSignal.aborted) setPending(false);
      }
    }
  }

  function saveConfirmed(saved: ReadPatient, command: RecoveryCommand, requestSignal: AbortSignal) {
    inactiveAge.current = null;
    setBaseline(saved);
    setDraft(fieldsFrom(saved));
    setMode(evidenceMode(saved));
    setReceipt(null);
    setReviewRequired(false);
    setConfirmed(false);
    setNotice("saved");
    resolveCommand(command);
    onSaved(saved, requestSignal);
  }

  async function createPatient(command: RecoveryCommand, requestSignal: AbortSignal) {
    try {
      const { data: saved } = await protectedRequest<ApiEnvelope<ReadPatient>>(command.path, {
        method: "POST", body: command.body, idempotencyKey: command.key, signal: requestSignal,
      });
      requestSignal.throwIfAborted();
      if (!saved || typeof saved.id !== "string" || !UUID.test(saved.id) || !Array.isArray(saved.name_parts) ||
          !sameField(saved.name_parts, (command.body as PatientFields).name_parts) ||
          saved.demographic_revision !== 0 || saved.lifecycle_revision !== 0 || saved.archived !== false) {
        throw new ApiError(503, "UNAVAILABLE");
      }
      saveConfirmed(saved, command, requestSignal);
    } catch (error) {
      if (requestSignal.aborted) return;
      const unknown = !(error instanceof ApiError) || isUnknownOutcome(error);
      if (unknown || receipt) {
        setReceipt(command);
        setNotice(unknown ? "unknownCreate" : noticeFor(error));
      } else {
        resolveCommand(command);
        setNotice(noticeFor(error));
      }
    }
  }

  async function updatePatient(command: RecoveryCommand, previous: ReadPatient, requestSignal: AbortSignal) {
    try {
      const { data: saved } = await protectedRequest<ApiEnvelope<ReadPatient>>(command.path, { method: "PATCH", body: command.body, signal: requestSignal });
      requestSignal.throwIfAborted();
      if (!saved || saved.id !== previous.id || !Array.isArray(saved.name_parts) ||
          ![previous.demographic_revision, previous.demographic_revision + 1].includes(saved.demographic_revision) ||
          typeof saved.archived !== "boolean" || !Number.isSafeInteger(saved.lifecycle_revision) ||
          saved.lifecycle_revision < previous.lifecycle_revision) throw new ApiError(503, "UNAVAILABLE");
      saveConfirmed(saved, command, requestSignal);
    } catch (error) {
      if (requestSignal.aborted) return;
      if (error instanceof ApiError && error.status === 409) {
        setNotice("conflict");
        await refreshCurrent(command, previous, "conflict", requestSignal);
      } else if (!(error instanceof ApiError) || isUnknownOutcome(error)) {
        setNotice("unknownEdit");
        await refreshCurrent(command, previous, "unknownEdit", requestSignal);
      } else {
        resolveCommand(command);
        setNotice(noticeFor(error));
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLocked() || !editable || pending || receipt || refreshRequired || (reviewRequired && !confirmed)) return;
    const invalid = validationErrors(draft, mode);
    setErrors(invalid);
    if (Object.keys(invalid).length) { setNotice("invalid"); return; }
    if (!baseline) {
      const command: RecoveryCommand = { ...createCommand(path, draft), method: "POST" };
      void runRequest(command, requestSignal => createPatient(command, requestSignal));
    } else if (Object.keys(changes).length) {
      const body = structuredClone({ ...changes, expected_demographic_revision: baseline.demographic_revision });
      const command: RecoveryCommand = { path, method: "PATCH", body };
      void runRequest(command, requestSignal => updatePatient(command, baseline, requestSignal));
    }
  }

  if (!mounted) return null;
  if (!editable) return <p className={styles.status} role="status">{t("archivedReadOnly")}</p>;
  const disabled = recovery.locked || pending || !!receipt || !!refreshRequired;
  const fieldLabel = (field: FieldName) => t(field);
  const errorMessage = (field: FieldName) => errors[field] ? <span id={uid + "-" + field + "-error"} className={styles.error}>{t(errors[field]!)}</span> : null;
  const inputProps = (field: FieldName, guidance?: string) => ({
    "data-field": field,
    "aria-invalid": !!errors[field],
    "aria-describedby": [guidance, errors[field] ? uid + "-" + field + "-error" : undefined].filter(Boolean).join(" ") || undefined,
  });
  const positive = notice === "saved" || notice === "matched" || notice === "review" || notice === "noChanges";

  return <form ref={form} method="post" onSubmit={submit} noValidate className={styles.panel} aria-busy={pending}>
    <h2>{t(baseline ? "editTitle" : "createTitle")}</h2>
    <div ref={summary} tabIndex={-1} role="status" className={!notice ? styles.quietStatus : positive ? styles.status : styles.error}>{notice ? t(notice) : ""}</div>
    {receipt && notice !== "unknownCreate" && <p className={styles.status}>{t("unknownCreate")}</p>}
    <fieldset disabled={disabled} className={styles.fields}>
      <legend>{t("identity")}</legend>
      <p className={`${styles.muted} ${styles.full}`} id={uid + "-name-guidance"}>{t("nameGuidance")}</p>
      {([0, 1, 2, 3] as const).map(index => {
        const part = draft.name_parts[index] ?? "";
        const invalid = index < draft.name_parts.length && (errors.name_parts === "required" ? !part.trim()
          : errors.name_parts === "invalidText" && invalidText(part));
        return <label className={styles.field} key={index}>
          <span>{t(("name" + (index + 1)) as "name1" | "name2" | "name3" | "name4")}</span>
          <input autoComplete="off" dir="auto" required={index < 3} value={part}
            onChange={event => editName(index, event.target.value)} data-field="name_parts" aria-invalid={invalid}
            aria-describedby={uid + "-name-guidance" + (invalid ? " " + uid + "-name_parts-error" : "")} />
        </label>;
      })}
      {errorMessage("name_parts")}
      <div className={styles.field}><label htmlFor={uid + "-phone_raw"}>{fieldLabel("phone_raw")}</label>
        <input id={uid + "-phone_raw"} type="tel" dir="ltr" autoComplete="off" value={draft.phone_raw ?? ""} onChange={event => editField("phone_raw", event.target.value || null)} {...inputProps("phone_raw")} />
        {errorMessage("phone_raw")}
      </div>
      {baseline && <div className={styles.field}><span>{t("normalizedPhone")}</span>
        {baseline.phone_normalized === null ? t("notRecorded") : <bdi dir="ltr" className={styles.numeric}>{baseline.phone_normalized}</bdi>}
      </div>}
    </fieldset>
    <fieldset disabled={disabled} className={styles.fields}>
      <legend>{t("ageEvidence")}</legend>
      <label><input type="radio" name={uid + "-evidence"} checked={mode === "birth"} onChange={() => switchEvidence("birth")} /> {t("birthMode")}</label>
      <label><input type="radio" name={uid + "-evidence"} checked={mode === "declared"} onChange={() => switchEvidence("declared")} /> {t("declaredMode")}</label>
      {mode === "birth" ? <div className={styles.field}><label htmlFor={uid + "-date_of_birth"}>{fieldLabel("date_of_birth")}</label>
        <input id={uid + "-date_of_birth"} type="date" required value={draft.date_of_birth ?? ""} onChange={event => editField("date_of_birth", event.target.value || null)} {...inputProps("date_of_birth", uid + "-date-guidance")} />
        <p className={styles.muted} id={uid + "-date-guidance"}>{t("dateGuidance")}</p>
        {errorMessage("date_of_birth")}
      </div> : <>
        <div className={styles.field}><label htmlFor={uid + "-declared_age"}>{fieldLabel("declared_age")}</label>
          <input id={uid + "-declared_age"} type="text" inputMode="decimal" dir="ltr" autoComplete="off" required value={draft.declared_age ?? ""} onChange={event => editField("declared_age", event.target.value || null)} {...inputProps("declared_age", uid + "-age-guidance")} />
          <p className={styles.muted} id={uid + "-age-guidance"}>{t("ageGuidance")}</p>
          {errorMessage("declared_age")}
        </div>
        <div className={styles.field}><label htmlFor={uid + "-age_reference_date"}>{fieldLabel("age_reference_date")}</label>
          <input id={uid + "-age_reference_date"} type="date" required value={draft.age_reference_date ?? ""} onChange={event => editField("age_reference_date", event.target.value || null)} {...inputProps("age_reference_date", uid + "-date-guidance")} />
          <p className={styles.muted} id={uid + "-date-guidance"}>{t("dateGuidance")}</p>
          {errorMessage("age_reference_date")}
        </div>
      </>}
    </fieldset>
    <fieldset disabled={disabled} className={`${styles.fields} ${styles.intakeFields}`}>
      <legend>{t("intake")}</legend>
      {intakeFields.map(field => <div className={styles.field} key={field}>
        <label htmlFor={uid + "-" + field}>{fieldLabel(field)}</label>
        <textarea id={uid + "-" + field} dir="auto" autoComplete="off" rows={2} value={draft[field] ?? ""} onChange={event => editField(field, event.target.value || null)} {...inputProps(field)} />
        {errorMessage(field)}
      </div>)}
    </fieldset>
    {reviewRequired && baseline && <section className={styles.section}>
      <h3>{t("currentRecord")}</h3>
      <dl className={styles.details}>{fieldNames.filter(field => Object.hasOwn(changes, field)).map(field => <div key={field}>
        <dt>{fieldLabel(field)}</dt><dd>{baseline[field] === null ? t("notRecorded") : <bdi dir={field === "phone_raw" || ageFields.some(ageField => ageField === field) ? "ltr" : "auto"}>{Array.isArray(baseline[field]) ? baseline.name_parts.join(" ") : baseline[field]}</bdi>}</dd>
      </div>)}</dl>
      <label><input type="checkbox" checked={confirmed} disabled={disabled} onChange={event => { if (!isLocked()) setConfirmed(event.target.checked); }} /> {t("confirmFresh")}</label>
    </section>}
    <div className={styles.actions}>
      {receipt ? <button type="button" className="button-primary" disabled={pending} onClick={() => void runRequest(receipt, requestSignal => createPatient(receipt, requestSignal))}>{t("reconcileReceipt")}</button> :
        refreshRequired && baseline ? <button type="button" className="button-primary" disabled={pending} onClick={() => {
          const command = activeCommand.current;
          if (command) void runRequest(command, requestSignal => refreshCurrent(command, baseline, refreshRequired, requestSignal));
        }}>{t("refreshRecord")}</button> :
          <button type="submit" className="button-primary" disabled={disabled || (reviewRequired && !confirmed) || (!!baseline && !Object.keys(changes).length)}>{t(pending ? "saving" : baseline ? "save" : "register")}</button>}
      {pending && <span role="status">{t("saving")}</span>}
      {onCancel && !receipt && !refreshRequired && <button type="button" className="button-secondary" disabled={disabled} onClick={() => { if (!isLocked()) onCancel(); }}>{t("cancel")}</button>}
    </div>
  </form>;
}
