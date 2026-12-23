// Capture-privacy sanitization for the native review session.
//
// The session reply is serialized into the private staging archive before
// PowerShell can reject it, so refused material must be classified here, in
// process memory, and only presence/classification flags may leave. Raw URL
// and visible text never reach serialization. The session only holds its own
// role credential, so visible-text matching covers that credential, the run
// marker and the generic leak patterns; the packet scan still checks both
// role credentials over the finalized evidence.

const GENERIC_LEAKS = [
  ["authorization header", /authorization\s*:\s*(bearer|basic)\s+\S+/i],
  ["session marker header", /x-carepulse-expected-session\s*:/i],
  ["session cookie", /(__Host-|next-auth\.session-token|session_token\s*[=:])/i],
  ["invitation or reset link", /https?:\/\/\S+\/(invite|invitation|reset-password|password-reset)\S*/i],
];

const PROOF_PATH = /\/(invite|invitation|reset-password|password-reset)/i;
const TOKEN_PARAM = /[?#].*(token|code|key|secret)=/i;

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// Kind of secret material visible in text, or null. Mirrors the PowerShell
// Find-SecretLeak semantics for the material this process can know.
export function visibleSecretKind(text, { email, password, marker } = {}) {
  const surface = String(text ?? "");
  if (password) {
    // Token bounds: a bare substring match flags unrelated data such as a
    // phone number containing a short numeric password.
    const bounded = new RegExp(`(?<![0-9A-Za-z])${escapeRegExp(password)}(?![0-9A-Za-z])`);
    if (bounded.test(surface)) return "password";
  }
  if (email && surface.includes(email)) return "email";
  if (marker && surface.includes(marker)) return "run marker";
  for (const [kind, pattern] of GENERIC_LEAKS) {
    if (pattern.test(surface)) return kind;
  }
  return null;
}

export function sanitizePrivacySurface(raw, secrets) {
  const url = String(raw?.url ?? "");
  let pathname = "";
  try {
    pathname = new URL(url).pathname;
  } catch {
    pathname = String(raw?.path ?? "");
  }
  const inviteOrResetPath = PROOF_PATH.test(url);
  const authPath = pathname.startsWith("/auth");
  return {
    passwordPresent: Boolean(raw?.passwordPresent),
    emailPresent: Boolean(raw?.emailPresent),
    authPath,
    inviteOrResetPath,
    tokenParamPresent: TOKEN_PARAM.test(url),
    visibleSecretKind: visibleSecretKind(raw?.text, secrets),
    pathClass: inviteOrResetPath ? "invite-or-reset" : authPath ? "auth" : "other",
  };
}

// A metrics URL may carry a token-like query; keep only origin and path, and
// withhold proof-link paths entirely because a segment can be the token.
export function sanitizeMetricsUrl(value) {
  try {
    const url = new URL(String(value ?? ""));
    if (PROOF_PATH.test(url.pathname)) return url.origin + "/[withheld]";
    return url.origin + url.pathname;
  } catch {
    return "[withheld]";
  }
}
