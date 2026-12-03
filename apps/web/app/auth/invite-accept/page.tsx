"use client";

import { useTranslations } from "next-intl";
import { AuthForm, AuthLinks, AuthNotice, AuthPanel, LoginLink } from "../auth-form";
import { asRecord, isRevision, submitAuth } from "../auth-requests";
import { useInvitationProof, uuidPattern } from "../proof-link";

function confirmedInvitation(reply: unknown, organization: string): boolean {
  const envelope = asRecord(reply);
  const invitation = asRecord(envelope?.data);
  if (!invitation || !isRevision(envelope?.revision)) return false;
  return (invitation.organization_id === organization && invitation.state === "ACTIVE" &&
    typeof invitation.staff_id === "string" && uuidPattern.test(invitation.staff_id)) ||
    (typeof invitation.id === "string" && uuidPattern.test(invitation.id) &&
      invitation.enabled === true && invitation.verified === true && isRevision(invitation.revision));
}

export default function AcceptInvitationPage() {
  const t = useTranslations("Auth");
  const { proof, state } = useInvitationProof();
  async function submitInvitation(form: FormData, signal: AbortSignal) {
    const invitation = proof.current;
    if (!invitation) return "inviteFailed" as const;
    return submitAuth("/api/auth/invite-accept", {
      ...invitation, name: String(form.get("name")), password: String(form.get("password")),
    }, (reply) => confirmedInvitation(reply, invitation.organization_id), "inviteFailed", signal);
  }
  return (
    <AuthPanel title={t("inviteTitle")} description={t("inviteDescription")}>
      {state === "checking" ? <p role="status">{t("checkingLink")}</p> : state === "invalid" ?
        <AuthNotice error>{t("invalidInvite")}</AuthNotice> :
        <AuthForm
          fields={[
            { name: "name", label: t("fullName"), autoComplete: "name", dir: "auto", maxLength: 128, pattern: "(?=.*\\S)[^\\u0000-\\u001f\\u007f-\\u009f]+" },
            { name: "password", label: t("password"), type: "password", autoComplete: "new-password", dir: "ltr", minLength: 8, maxLength: 128, hint: t("passwordHint") },
          ]}
          submitLabel={t("activate")}
          pendingLabel={t("activating")}
          successMessage={t("inviteSuccess")}
          submit={submitInvitation}
          onSuccess={() => { proof.current = null; }}
        />}
      <AuthLinks><LoginLink /></AuthLinks>
    </AuthPanel>
  );
}
