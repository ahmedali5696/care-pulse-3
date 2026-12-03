"use client";

import { useEffect, useRef, useState } from "react";

export const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export type InvitationProof = {
  organization_id: string;
  invitation_id: string;
  proof: string;
};

type LinkFields = { organization: string; reference: string; proof: string };

function readFragment(): LinkFields | null {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const keys = ["organization_id", "proof_reference", "proof"];
  if (Array.from(params.keys()).length !== keys.length || keys.some((key) => params.getAll(key).length !== 1)) return null;
  const organization = params.get("organization_id") ?? "";
  if (!uuidPattern.test(organization)) return null;
  return { organization, reference: params.get("proof_reference") ?? "", proof: params.get("proof") ?? "" };
}

function invitationProof(fields: LinkFields): InvitationProof | null {
  if (!uuidPattern.test(fields.reference) || !/^[A-Za-z0-9_-]{43}$/.test(fields.proof)) return null;
  return { organization_id: fields.organization, invitation_id: fields.reference, proof: fields.proof };
}

function resetProof(fields: LinkFields): string | null {
  if (!/^[0-9a-f]{64}$/.test(fields.reference) || !/^[A-Za-z0-9_-]{24}$/.test(fields.proof)) return null;
  return fields.proof;
}

function useProofLink<T>(path: string, parse: (fields: LinkFields) => T | null) {
  const proof = useRef<T | null>(null);
  const consumed = useRef(false);
  const [state, setState] = useState<"checking" | "valid" | "invalid">("checking");

  useEffect(() => {
    if (consumed.current) return;
    consumed.current = true;
    const fields = readFragment();
    // Remove the bearer before exposing any actionable form, preserving Next's router state.
    window.history.replaceState(window.history.state, "", path);
    proof.current = fields ? parse(fields) : null;
    setState(proof.current === null ? "invalid" : "valid");
  }, [path, parse]);

  return { proof, state };
}

export function useInvitationProof() {
  return useProofLink("/auth/invite-accept", invitationProof);
}

export function useResetProof() {
  return useProofLink("/auth/reset", resetProof);
}
