"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { AuthForm, AuthLinks, AuthNotice, AuthPanel, LoginLink } from "../auth-form";
import { asRecord, submitAuth } from "../auth-requests";
import { useResetProof } from "../proof-link";

export default function ResetPage() {
  const t = useTranslations("Auth");
  const { proof, state } = useResetProof();
  return (
    <AuthPanel title={t("resetTitle")} description={t("resetDescription")}>
      {state === "checking" ? <p role="status">{t("checkingLink")}</p> : state === "invalid" ?
        <AuthNotice error>{t("invalidReset")}</AuthNotice> :
        <AuthForm
          fields={[{ name: "newPassword", label: t("newPassword"), type: "password", autoComplete: "new-password", dir: "ltr", minLength: 8, maxLength: 128, hint: t("passwordHint") }]}
          submitLabel={t("resetPassword")}
          pendingLabel={t("resetting")}
          successMessage={t("resetSuccess")}
          submit={(form, signal) => proof.current ? submitAuth("/api/auth/reset-complete", {
            token: proof.current, newPassword: String(form.get("newPassword")),
          }, (reply) => asRecord(asRecord(reply)?.data)?.success === true, "resetFailed", signal) : Promise.resolve("resetFailed")}
          onSuccess={() => { proof.current = null; }}
        />}
      <AuthLinks>
        <LoginLink />
        <Link href="/auth/recovery">{t("forgotPassword")}</Link>
      </AuthLinks>
    </AuthPanel>
  );
}
