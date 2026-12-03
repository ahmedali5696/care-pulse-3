import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";
import { sessionResponse } from "../../auth/http";
import { ClinicShell } from "../../components/clinic-shell";
import { parseSession, type Session } from "../../lib/api";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

async function liveSession(): Promise<Session | null> {
  const incoming = await headers();
  const response = await sessionResponse(new Request("http://localhost:3000/api/session", {
    headers: { cookie: incoming.get("cookie") ?? "" },
  }));
  if (response.status === 401 || response.status === 403) redirect("/auth/login");
  if (!response.ok) return null;
  try { return parseSession(await response.json()); }
  catch { return null; }
}

export default async function ClinicLayout({ children }: { children: ReactNode }) {
  const session = await liveSession();
  if (session) return <ClinicShell initialSession={session}>{children}</ClinicShell>;
  const t = await getTranslations("shell");
  return <main className="status-message" role="alert">
    <h1>{t("sessionUnavailable")}</h1>
    <form method="get"><button className="button-primary" type="submit">{t("retry")}</button></form>
  </main>;
}
