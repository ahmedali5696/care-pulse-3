"use client";

import { useEffect, useRef, useState } from "react";

declare global {
  interface Window {
    __carepulseTakeAuthFragment?: (expectedPath: string) => string;
  }
}

export const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export type InvitationProof = {
  organization_id: string;
  invitation_id: string;
  proof: string;
};

type LinkFields = { organization: string; reference: string; proof: string };

function readFragment(fragment: string): LinkFields | null {
  const params = new URLSearchParams(fragment);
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
    const fields = readFragment(window.__carepulseTakeAuthFragment?.(path) ?? "");
    // A missed bootstrap or late proof must not be recovered from contaminated router state.
    if (window.location.hash || window.location.search) {
      window.history.replaceState(null, "", path);
      window.location.reload();
      return;
    }
    proof.current = fields ? parse(fields) : null;
    setState(proof.current === null ? "invalid" : "valid");
  }, [path, parse]);

  useEffect(() => {
    const clearProof = () => {
      proof.current = null;
      setState("invalid");
    };
    const rejectLateFragment = () => {
      if (window.location.pathname !== path || (!window.location.hash && !window.location.search)) return;
      clearProof();
      window.history.replaceState(null, "", path);
      window.location.reload();
    };
    window.addEventListener("pagehide", clearProof);
    window.addEventListener("hashchange", rejectLateFragment);
    return () => {
      window.removeEventListener("pagehide", clearProof);
      window.removeEventListener("hashchange", rejectLateFragment);
    };
  }, [path]);

  return { proof, state };
}

export function useInvitationProof() {
  return useProofLink("/auth/invite-accept", invitationProof);
}

export function useResetProof() {
  return useProofLink("/auth/reset", resetProof);
}
