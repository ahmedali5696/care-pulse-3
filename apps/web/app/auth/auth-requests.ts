import { ApiError, apiRequest } from "../../lib/api";
import type { AuthError } from "./auth-form";

export function asRecord(input: unknown): Record<string, unknown> | null {
  return input !== null && typeof input === "object" && !Array.isArray(input)
    ? input as Record<string, unknown> : null;
}

export function isRevision(input: unknown): boolean {
  return typeof input === "number" && Number.isSafeInteger(input) && input >= 0;
}

function errorKey(error: unknown, rejected: AuthError): AuthError {
  if (!(error instanceof ApiError)) return "unknownOutcome";
  switch (error.status) {
    case 0:
    case 503: return "unknownOutcome";
    case 401:
    case 403:
    case 409: return rejected;
    case 422: return "invalidInput";
    case 429: return "rateLimited";
    default: return "unavailable";
  }
}

export async function submitAuth(path: string, body: object, confirmed: (reply: unknown) => boolean, rejected: AuthError, signal: AbortSignal): Promise<AuthError | null> {
  try {
    const reply = await apiRequest<unknown>(path, { method: "POST", body, signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]) });
    return confirmed(reply) ? null : "unknownOutcome";
  } catch (error) {
    return errorKey(error, rejected);
  }
}
