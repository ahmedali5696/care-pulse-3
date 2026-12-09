"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from "react";
import styles from "./auth.module.css";

export type AuthError = "invalidCredentials" | "invalidInput" | "rateLimited" | "unavailable" | "unknownOutcome" | "inviteFailed" | "resetFailed";

export function AuthPanel({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <section className={styles.panel} aria-labelledby="auth-title">
      <h1 id="auth-title">{title}</h1>
      <p className={styles.description}>{description}</p>
      {children}
    </section>
  );
}

export function AuthNotice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  const notice = useRef<HTMLParagraphElement>(null);
  useEffect(() => { notice.current?.focus(); }, []);
  return <p ref={notice} tabIndex={-1} role={error ? "alert" : "status"} className={`status-message ${styles.notice} ${error ? styles.error : styles.success}`}>{children}</p>;
}

export function AuthLinks({ children }: { children: ReactNode }) {
  return <nav className={styles.actions}>{children}</nav>;
}

export function LoginLink() {
  const t = useTranslations("Auth");
  return <Link href="/auth/login">{t("backToLogin")}</Link>;
}

export type AuthField = InputHTMLAttributes<HTMLInputElement> & { name: string; label: string; hint?: string };

type FieldError = { name: string; message: "fieldRequired" | "emailFormat" | "nameFormat" | "passwordHint" | "invalidInput" };

function invalidInput(input: HTMLInputElement): FieldError {
  const { validity, name, type } = input;
  const message = validity.valueMissing ? "fieldRequired" :
    type === "email" ? "emailFormat" : name === "name" ? "nameFormat" :
    type === "password" && (validity.tooShort || validity.tooLong) ? "passwordHint" : "invalidInput";
  return { name, message };
}

function Field({ field, error }: { field: AuthField; error?: string }) {
  const { label, hint, name, ...input } = field;
  const hintId = hint && hint !== error ? `${name}-hint` : undefined;
  const errorId = error ? `${name}-error` : undefined;
  const description = [hintId, errorId].filter(Boolean).join(" ") || undefined;
  return (
    <div className={styles.field}>
      <label htmlFor={name}>{label}</label>
      <input {...input} id={name} name={name} required aria-invalid={!!error || undefined} aria-describedby={description} />
      {hintId && <span className={styles.hint} id={hintId}>{hint}</span>}
      {error && <span className={styles.fieldError} id={errorId}>{error}</span>}
    </div>
  );
}

type AuthFormProps = {
  fields: AuthField[];
  submitLabel: string;
  pendingLabel: string;
  submit: (form: FormData, signal: AbortSignal) => Promise<AuthError | null>;
  successMessage: string;
  onSuccess?: () => void;
};

export function AuthForm({ fields, submitLabel, pendingLabel, submit, successMessage, onSuccess }: AuthFormProps) {
  const t = useTranslations("Auth");
  const pending = useRef(false);
  const mounted = useRef(false);
  const request = useRef<AbortController | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<AuthError | null>(null);
  const [invalidField, setInvalidField] = useState<FieldError | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const errorSummary = useRef<HTMLParagraphElement>(null);
  const formRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    mounted.current = true;
    setHydrated(true);
    const onPageHide = () => { request.current?.abort(); };
    const onPageShow = (event: PageTransitionEvent) => { if (event.persisted) window.location.reload(); };
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      mounted.current = false;
      request.current?.abort();
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, []);

  useEffect(() => {
    if (invalidField) {
      const input = formRef.current?.elements.namedItem(invalidField.name);
      if (input instanceof HTMLInputElement) input.focus();
    } else if (error) errorSummary.current?.focus();
  }, [error, invalidField, busy]);

  async function submitForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!hydrated || pending.current || confirmed) return;
    const form = event.currentTarget;
    const invalid = Array.from(form.elements).find((element): element is HTMLInputElement => element instanceof HTMLInputElement && !element.validity.valid);
    if (invalid) {
      setError(null);
      setInvalidField(invalidInput(invalid));
      return;
    }
    const submitted = new FormData(form);
    const controller = new AbortController();
    request.current = controller;
    pending.current = true;
    setBusy(true);
    setError(null);
    setInvalidField(null);
    let failure: AuthError | null;
    try {
      failure = await submit(submitted, controller.signal);
    } catch {
      // A transport or response failure cannot establish whether the operation committed.
      failure = "unknownOutcome";
    }
    if (!mounted.current || controller.signal.aborted) return;
    request.current = null;
    pending.current = false;
    setBusy(false);
    if (failure) { setError(failure); return; }
    form.reset();
    setConfirmed(true);
    onSuccess?.();
  }

  if (confirmed) return <AuthNotice>{successMessage}</AuthNotice>;
  return (
    <>
      <form ref={formRef} className={styles.form} method="post" noValidate onSubmit={submitForm} aria-busy={busy}
        onInput={event => { if (event.target instanceof HTMLInputElement && event.target.name === invalidField?.name) setInvalidField(null); }}>
        <fieldset disabled={!hydrated || busy}>
          {fields.map(field => <Field key={field.name} field={field} error={invalidField?.name === field.name ? t(invalidField.message, { field: field.label }) : undefined} />)}
        </fieldset>
        {error && <p id="auth-error" ref={errorSummary} className={`status-message ${styles.notice} ${styles.error}`} role="alert" tabIndex={-1}>{t(error)}</p>}
        <button type="submit" className="button-primary" disabled={!hydrated || busy}>{busy ? pendingLabel : submitLabel}</button>
      </form>
      <span role="status" className={styles.srOnly}>{busy ? pendingLabel : ""}</span>
    </>
  );
}
