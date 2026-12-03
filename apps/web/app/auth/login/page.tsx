"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { AuthForm, AuthLinks, AuthPanel } from "../auth-form";
import { asRecord, isRevision, submitAuth } from "../auth-requests";
import { uuidPattern } from "../proof-link";

function confirmedLogin(reply: unknown): boolean {
  const session = asRecord(asRecord(reply)?.data);
  return !!session && typeof session.id === "string" && uuidPattern.test(session.id) &&
    typeof session.organization_id === "string" && uuidPattern.test(session.organization_id) &&
    isRevision(session.revision) && (session.role === "DOCTOR_OWNER" || session.role === "RECEPTIONIST");
}

export default function LoginPage() {
  const t = useTranslations("Auth");
  return (
    <AuthPanel title={t("loginTitle")} description={t("loginDescription")}>
      <AuthForm
        fields={[
          { name: "email", label: t("email"), type: "email", autoComplete: "username", dir: "ltr" },
          { name: "password", label: t("password"), type: "password", autoComplete: "current-password", dir: "ltr" },
        ]}
        submitLabel={t("signIn")}
        pendingLabel={t("signingIn")}
        successMessage={t("signedIn")}
        submit={(form, signal) => submitAuth("/api/auth/login", {
          email: String(form.get("email")), password: String(form.get("password")),
        }, confirmedLogin, "invalidCredentials", signal)}
        onSuccess={() => window.location.replace("/")}
      />
      <AuthLinks><Link href="/auth/recovery">{t("forgotPassword")}</Link></AuthLinks>
    </AuthPanel>
  );
}
