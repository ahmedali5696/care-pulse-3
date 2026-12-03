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

function Field({ field, invalid, errorId }: { field: AuthField; invalid: boolean; errorId?: string }) {
  const { label, hint, name, ...input } = field;
  const hintId = hint ? `${name}-hint` : undefined;
  const description = [hintId, errorId].filter(Boolean).join(" ") || undefined;
  return (
    <div className={styles.field}>
      <label htmlFor={name}>{label}</label>
      <input {...input} id={name} name={name} required aria-invalid={invalid || undefined} aria-describedby={description} />
      {hint && <span className={styles.hint} id={hintId}>{hint}</span>}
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
  const [invalidField, setInvalidField] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const errorSummary = useRef<HTMLParagraphElement>(null);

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
    if (error && !invalidField) errorSummary.current?.focus();
  }, [error, invalidField, busy]);

  async function submitForm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!hydrated || pending.current || confirmed) return;
    const form = event.currentTarget;
    const invalid = Array.from(form.elements).find((element): element is HTMLInputElement => element instanceof HTMLInputElement && !element.validity.valid);
    if (invalid) {
      setError("invalidInput");
      setInvalidField(invalid.name);
      invalid.focus();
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
      <form className={styles.form} method="post" noValidate onSubmit={submitForm} aria-busy={busy}>
        <fieldset disabled={!hydrated || busy}>
          {fields.map((field) => <Field key={field.name} field={field} invalid={invalidField === field.name} errorId={invalidField === field.name ? "auth-error" : undefined} />)}
        </fieldset>
        {error && <p id="auth-error" ref={errorSummary} className={`status-message ${styles.notice} ${styles.error}`} role="alert" tabIndex={-1}>{t(error)}</p>}
        <button type="submit" className="button-primary" disabled={!hydrated || busy}>{busy ? pendingLabel : submitLabel}</button>
      </form>
      <span role="status" className={styles.srOnly}>{busy ? pendingLabel : ""}</span>
    </>
  );
}
