// Capture-privacy sanitization for the native review session.
//
// The session reply is serialized into the private staging archive before
// PowerShell can reject it, so refused material must be classified here, in
// process memory, and only presence/classification flags may leave. Raw URL
// and visible text never reach serialization. Each session holds both role
// credentials (its own plus the peer role's, passed by environment only), so
// visible-text matching covers either role's credential, the run marker and
// the generic leak patterns before serialization; the PowerShell
// Find-SecretLeak check and the finalized packet scan remain as
// defense-in-depth over the evidence.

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

// Both role credentials for one session, from the environment only. Fails
// closed: a session that cannot check either role's credential must not
// start capturing, because a peer credential could otherwise serialize into
// staging before PowerShell's both-role check could reject it. The error
// names the missing variables only, never a value.
export function collectSessionSecrets(env, marker) {
  const names = ["CP_NR_EMAIL", "CP_NR_PASSWORD", "CP_NR_PEER_EMAIL", "CP_NR_PEER_PASSWORD"];
  const missing = names.filter(name => !env?.[name]);
  if (!marker) missing.push("run marker");
  if (missing.length) {
    throw new Error(`credential environment missing: ${missing.join(", ")}`);
  }
  return {
    credentials: [
      { email: env.CP_NR_EMAIL, password: env.CP_NR_PASSWORD },
      { email: env.CP_NR_PEER_EMAIL, password: env.CP_NR_PEER_PASSWORD },
    ],
    marker,
  };
}

// Kind of secret material visible in text, or null. `secrets` is
// { credentials: [{ email, password }, ...], marker } covering both roles.
// Mirrors the PowerShell Find-SecretLeak semantics for that material.
export function visibleSecretKind(text, { credentials = [], marker } = {}) {
  const surface = String(text ?? "");
  for (const { password } of credentials) {
    if (!password) continue;
    // Token bounds: a bare substring match flags unrelated data such as a
    // phone number containing a short numeric password.
    const bounded = new RegExp(`(?<![0-9A-Za-z])${escapeRegExp(password)}(?![0-9A-Za-z])`);
    if (bounded.test(surface)) return "password";
  }
  for (const { email } of credentials) {
    if (email && surface.includes(email)) return "email";
  }
  if (marker && surface.includes(marker)) return "run marker";
  for (const [kind, pattern] of GENERIC_LEAKS) {
    if (pattern.test(surface)) return kind;
  }
  return null;
}

// Withhold a leaking ARIA snapshot here: the reply is archived in staging
// before PowerShell could reject it, so only the classification may leave.
export function sanitizeAriaSnapshot(snapshot, secrets) {
  const leak = visibleSecretKind(snapshot, secrets);
  return leak ? { snapshot: null, snapshotRefused: leak } : { snapshot };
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
