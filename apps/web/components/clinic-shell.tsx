"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode, type RefObject } from "react";
import { LayoutGrid, CalendarCheck, CalendarDays, ClipboardCheck, ListOrdered, LogOut, ArrowRight, Users } from "lucide-react";
import { apiRequest, ApiError, bindProtectedRequest, getSession, sameAuthority, SESSION_LOST, SESSION_UNAVAILABLE, type Session } from "../lib/api";
import { RecoveryNotice, useCommandRecovery, type RecoveryControl } from "./command-recovery";
import { LocaleSwitcher } from "./locale-switcher";
import type { PatientQuery } from "./patients/patient-choice";
import styles from "./clinic-shell.module.css";

type Phase = "ready" | "checking" | "unavailable" | "lost" | "signingOut" | "logoutFailed";
type DirectoryReturn = { query: PatientQuery; trail: (string | undefined)[]; patientId: string };
const ProtectedContext = createContext<{ session: Session; signal: AbortSignal; request: typeof apiRequest; recovery: RecoveryControl; ready: boolean; directoryReturn: RefObject<DirectoryReturn | null> } | null>(null);

export function useProtectedSession() {
  const scope = useContext(ProtectedContext);
  if (!scope) throw new Error("Protected content requires ClinicShell");
  return scope;
}

function roleKey(session: Session) {
  if (session.role === "DOCTOR_OWNER") return "owner";
  return session.operational_manager ? "manager" : "receptionist";
}

function useLiveSession(initialSession: Session, pathname: string) {
  const [session] = useState(initialSession);
  const [phase, setPhase] = useState<Phase>("checking");
  const liveSession = useRef(initialSession);
  const scope = useRef(new AbortController());
  const check = useRef<AbortController | null>(null);
  const terminal = useRef(false);
  const logoutRequest = useRef<AbortController | null>(null);
  const shell = useRef<HTMLDivElement>(null);
  const restoreFocus = useRef<HTMLElement | null>(null);

  const rememberFocus = useCallback(() => {
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && shell.current?.contains(focused)) restoreFocus.current = focused;
    else if (!restoreFocus.current && focused?.closest("#session-notice")) restoreFocus.current = document.getElementById("clinic-content");
  }, []);

  const clearProtected = useCallback(() => {
    terminal.current = true;
    restoreFocus.current = null;
    scope.current.abort();
    check.current?.abort();
    if (shell.current) shell.current.hidden = true;
  }, []);

  const loseSession = useCallback(() => {
    if (terminal.current) return;
    clearProtected();
    setPhase("lost");
    window.location.replace("/auth/login");
  }, [clearProtected]);

  const revalidate = useCallback(async () => {
    if (terminal.current || check.current) return;
    const controller = new AbortController();
    check.current = controller;
    rememberFocus();
    setPhase("checking");
    try {
      const fresh = await getSession(AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)]));
      if (controller.signal.aborted || terminal.current) return;
      if (!sameAuthority(liveSession.current, fresh)) { loseSession(); return; }
      if (scope.current.signal.aborted) {
        scope.current = new AbortController();
      }
      setPhase("ready");
    } catch (error) {
      if (controller.signal.aborted || terminal.current) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) loseSession();
      else setPhase("unavailable");
    } finally {
      if (check.current === controller) check.current = null;
    }
  }, [loseSession, rememberFocus]);

  useEffect(() => {
    const visible = () => { if (document.visibilityState === "visible") void revalidate(); };
    const offline = () => {
      if (terminal.current) return;
      rememberFocus();
      check.current?.abort();
      check.current = null;
      if (shell.current) shell.current.hidden = true;
      setPhase("unavailable");
    };
    const pageHide = () => {
      clearProtected();
      logoutRequest.current?.abort();
      setPhase("lost");
    };
    const pageShow = (event: PageTransitionEvent) => { if (event.persisted) window.location.reload(); };
    window.addEventListener(SESSION_LOST, loseSession);
    window.addEventListener(SESSION_UNAVAILABLE, offline);
    window.addEventListener("focus", visible);
    window.addEventListener("online", revalidate);
    window.addEventListener("offline", offline);
    window.addEventListener("pagehide", pageHide);
    window.addEventListener("pageshow", pageShow);
    document.addEventListener("visibilitychange", visible);
    void revalidate();
    return () => {
      scope.current.abort();
      check.current?.abort();
      logoutRequest.current?.abort();
      check.current = null;
      window.removeEventListener(SESSION_LOST, loseSession);
      window.removeEventListener(SESSION_UNAVAILABLE, offline);
      window.removeEventListener("focus", visible);
      window.removeEventListener("online", revalidate);
      window.removeEventListener("offline", offline);
      window.removeEventListener("pagehide", pageHide);
      window.removeEventListener("pageshow", pageShow);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [clearProtected, loseSession, revalidate, rememberFocus]);

  useEffect(() => {
    if (phase !== "ready" || !restoreFocus.current) return;
    const target = restoreFocus.current;
    restoreFocus.current = null;
    const focusable = target.isConnected ? target : document.getElementById("clinic-content");
    focusable?.focus({ preventScroll: true });
  }, [phase]);

  useLayoutEffect(() => {
    if (!sameAuthority(liveSession.current, initialSession)) loseSession();
    else void revalidate();
  }, [initialSession, pathname, loseSession, revalidate]);

  async function signOut() {
    if (logoutRequest.current) return;
    const controller = new AbortController();
    logoutRequest.current = controller;
    clearProtected();
    setPhase("signingOut");
    try {
      const result = await apiRequest<{ data?: { success?: unknown } }>("/api/auth/logout", { method: "POST", signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)]) });
      if (result.data?.success !== true) throw new ApiError(503, "UNAVAILABLE");
      if (!controller.signal.aborted) window.location.replace("/auth/login");
    } catch {
      if (!controller.signal.aborted) setPhase("logoutFailed");
    } finally { if (logoutRequest.current === controller) logoutRequest.current = null; }
  }

  return { session, phase, signal: scope.current.signal, shell, revalidate, signOut };
}

function SessionNotice({ phase, retry, signOut }: { phase: Phase; retry: () => void; signOut: () => void }) {
  const t = useTranslations("shell");
  const [retrying, setRetrying] = useState(false);
  const retryButton = useRef<HTMLButtonElement>(null);
  const unavailable = phase === "unavailable" || phase === "logoutFailed";
  useEffect(() => {
    if (phase === "ready") setRetrying(false);
    if (unavailable && document.activeElement === document.body) retryButton.current?.focus();
  }, [phase, unavailable]);
  if (phase === "ready") return null;
  const retryPending = retrying && (phase === "checking" || phase === "signingOut");
  const failed = unavailable || phase === "lost";
  return <main id="session-notice" className={styles.status}>
    <div role="status">{!failed && <h1>{t(phase === "signingOut" ? "signingOut" : "checkingSession")}</h1>}</div>
    <div role="alert">{failed && <h1>{t(phase === "logoutFailed" ? "signOutFailed" : "sessionUnavailable")}</h1>}</div>
    {(unavailable || retryPending) && <button ref={retryButton} type="button" className="button-primary" aria-disabled={retryPending} onClick={() => {
      if (!unavailable) return;
      setRetrying(true);
      if (phase === "logoutFailed") signOut(); else retry();
    }}>{t("retry")}</button>}
    {phase === "unavailable" && <button className={`button-secondary ${styles.statusExit}`} onClick={signOut}>{t("signOut")}</button>}
  </main>;
}

function ClinicNavigation({ pathname, permitExit }: { pathname: string; permitExit: () => boolean }) {
  const t = useTranslations("shell");
  return <nav className={styles.nav} aria-label={t("navigation")}>
    <div className={styles.navLabel}>{t("workspace")}</div>
    {([{ href: "/", key: "workspace", Icon: LayoutGrid }, { href: "/patients", key: "patients", Icon: Users }, { href: "/appointments", key: "appointments", Icon: CalendarDays }, { href: "/intake", key: "intake", Icon: ClipboardCheck }, { href: "/reception", key: "reception", Icon: ListOrdered }, { href: "/reconciliation", key: "reconciliation", Icon: CalendarCheck }] as const).map(({ href, key, Icon }) => (
      <Link key={href} href={href} prefetch={false} onNavigate={event => { if (!permitExit()) event.preventDefault(); }} className={`${styles.navLink} ${pathname === href || (href !== "/" && pathname.startsWith(href + "/")) ? styles.active : ""}`} aria-current={pathname === href || (href !== "/" && pathname.startsWith(href + "/")) ? "page" : undefined}>
        <Icon size={20} aria-hidden="true" /><span>{t(key)}</span>
      </Link>
    ))}
  </nav>;
}

export function ClinicShell({ initialSession, children }: { initialSession: Session; children: ReactNode }) {
  const t = useTranslations("shell");
  const pathname = usePathname();
  const { session, phase, signal, shell, revalidate, signOut } = useLiveSession(initialSession, pathname);
  const request = useMemo(() => bindProtectedRequest(session, signal), [session, signal]);
  const recovery = useCommandRecovery(session, signal, pathname);
  const directoryReturn = useRef<DirectoryReturn | null>(null);
  const notice = useRef<HTMLElement>(null);
  const detached = recovery.pending?.detached;
  useLayoutEffect(() => {
    const clear = () => { directoryReturn.current = null; };
    clear();
    if (signal.aborted) return;
    signal.addEventListener("abort", clear, { once: true });
    return () => { signal.removeEventListener("abort", clear); clear(); };
  }, [signal, recovery.generation]);
  useLayoutEffect(() => {
    const saved = directoryReturn.current;
    if (saved && (signal.aborted || phase === "unavailable" || detached ||
        (pathname !== "/patients" && pathname !== "/patients/" + saved.patientId))) directoryReturn.current = null;
  }, [pathname, phase, signal, detached]);
  useEffect(() => {
    if (detached && phase === "ready") notice.current?.focus();
  }, [detached, phase]);
  useLayoutEffect(() => {
    if (recovery.generation > 0 && !signal.aborted) document.getElementById("clinic-content")?.focus({ preventScroll: true });
  }, [recovery.generation, signal]);

  function permitExit() {
    if (!recovery.isLocked()) return true;
    notice.current?.focus();
    return false;
  }

  function guardLink(event: MouseEvent<HTMLDivElement>) {
    if (!recovery.isLocked() || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const anchor = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
    if (!anchor || anchor.target === "_blank" || anchor.hasAttribute("download") || anchor.getAttribute("href")?.startsWith("#")) return;
    if (new URL(anchor.href).origin === window.location.origin && !permitExit()) event.preventDefault();
  }
  const role = t(roleKey(session));
  const location = t(pathname === "/reconciliation" ? "reconciliation" : pathname === "/reception" ? "reception" : pathname === "/intake" ? "intake" : pathname === "/appointments" ? "appointments" : pathname === "/patients" || pathname.startsWith("/patients/") ? "patients" : pathname.startsWith("/visits/") ? "visit" : "workspace");
  const cleared = phase === "lost" || phase === "signingOut" || phase === "logoutFailed" || !sameAuthority(session, initialSession);
  return <>
    {!cleared && <div ref={shell} className={styles.shell} hidden={phase !== "ready"} onClickCapture={guardLink}>
      <a href="#clinic-content" className={styles.skipLink}>{t("skipToContent")}</a>
      <aside className={styles.rail}>
        <Link href="/" prefetch={false} onNavigate={event => { if (!permitExit()) event.preventDefault(); }} className={styles.brand}>{t("brand")}</Link>
        <ClinicNavigation pathname={pathname} permitExit={permitExit} />
        <div className={styles.railFooter}>
          <strong className={styles.role}>{role}</strong>
          <button className={styles.logout} onClick={signOut}><LogOut size={18} aria-hidden="true" />{t("signOut")}</button>
        </div>
      </aside>
      <div className={styles.mainColumn}>
        <header className={styles.header}>
          <div className={styles.location}><span className={styles.marker}>{t("currentLocation")}</span> {location}</div>
          <div className={styles.headerTools}><LocaleSwitcher onBeforeChange={permitExit} /><span className={styles.headerRole}>{role}</span></div>
        </header>
        <main id="clinic-content" tabIndex={-1} className={styles.content}>
          <RecoveryNotice recovery={recovery} notice={notice} />
          <ProtectedContext.Provider key={recovery.generation} value={{ session, signal, request, recovery, ready: phase === "ready", directoryReturn }}>
            {children}
          </ProtectedContext.Provider>
        </main>
      </div>
    </div>}
    <SessionNotice phase={phase} retry={revalidate} signOut={signOut} />
  </>;
}

export function ClinicWorkspace() {
  const t = useTranslations("shell");
  const { session, recovery } = useProtectedSession();
  const permission = `${roleKey(session)}Description` as const;
  return <div className={styles.workspace}>
    <h1>{t("workspace")}</h1>
    <p className={styles.intro}>{t("workspaceDescription")}</p>
    <section aria-labelledby="operations-title">
      <h2 id="operations-title">{t("operations")}</h2>
      <div className={styles.operationRow}>
        <div className={styles.operationCopy}>
          <h3>{t("patients")}</h3><p>{t("patientsDescription")}</p>
        </div>
        <Link href="/patients" prefetch={false} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }} className={`button-primary ${styles.action}`}>{t("openPatients")} <ArrowRight size={19} aria-hidden="true" /></Link>
      </div>
      <div className={styles.operationRow}>
        <div className={styles.operationCopy}>
          <h3>{t("appointments")}</h3><p>{t("appointmentsDescription")}</p>
        </div>
        <Link href="/appointments" prefetch={false} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }} className={`button-primary ${styles.action}`}>{t("openAppointments")} <ArrowRight size={19} aria-hidden="true" /></Link>
      </div>
      <div className={styles.operationRow}>
        <div className={styles.operationCopy}>
          <h3>{t("intake")}</h3><p>{t("intakeDescription")}</p>
        </div>
        <Link href="/intake" prefetch={false} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }} className={`button-primary ${styles.action}`}>{t("openIntake")} <ArrowRight size={19} aria-hidden="true" /></Link>
      </div>
      <div className={styles.operationRow}>
        <div className={styles.operationCopy}>
          <h3>{t("reconciliation")}</h3><p>{t("reconciliationDescription")}</p>
        </div>
        <Link href="/reconciliation" prefetch={false} onNavigate={event => { if (recovery.isLocked()) event.preventDefault(); }} className={`button-primary ${styles.action}`}>{t("openReconciliation")} <ArrowRight size={19} aria-hidden="true" /></Link>
      </div>
    </section>
    <section className={styles.permission} aria-labelledby="permissions-title">
      <h2 id="permissions-title">{t("permissionContext")}</h2>
      <p>{t(permission)}</p>
    </section>
  </div>;
}
