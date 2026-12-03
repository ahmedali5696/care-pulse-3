"use client";

import { useTranslations } from "next-intl";
import { AuthForm, AuthLinks, AuthPanel, LoginLink } from "../auth-form";
import { asRecord, submitAuth } from "../auth-requests";

export default function RecoveryPage() {
  const t = useTranslations("Auth");
  return (
    <AuthPanel title={t("recoveryTitle")} description={t("recoveryDescription")}>
      <AuthForm
        fields={[{ name: "email", label: t("email"), type: "email", autoComplete: "email", dir: "ltr", maxLength: 254, pattern: "[^\\s@]+@[^\\s@]+\\.[^\\s@]+" }]}
        submitLabel={t("sendResetLink")}
        pendingLabel={t("sending")}
        successMessage={t("recoveryAcknowledged")}
        submit={(form, signal) => submitAuth("/api/auth/reset-request", { email: String(form.get("email")) },
          (reply) => asRecord(asRecord(reply)?.data)?.acknowledged === true, "unavailable", signal)}
      />
      <AuthLinks><LoginLink /></AuthLinks>
    </AuthPanel>
  );
}
