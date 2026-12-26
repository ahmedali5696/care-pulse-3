// Exit diagnostics are strictly enumerated: free-form error text can carry
// URLs, headers or credentials, and arbitrary identifier-shaped strings
// could smuggle the same material in, so only values from the fixed sets
// below are ever serialized. Unknown names/codes/stages drop to a safe
// fallback or are omitted, never echoed.
const ENUMERATED = {
  event: new Set([
    "unhandled-rejection", "uncaught-exception", "page-crash", "page-close",
    "context-close", "browser-disconnected", "failNext",
  ]),
  stage: new Set([
    "armed", "forward-begin", "forwarded", "replaced", "passed-through",
    "forward-failed", "aborted", "abort-failed",
  ]),
  errorName: new Set([
    "Error", "TypeError", "RangeError", "SyntaxError", "ReferenceError",
    "EvalError", "URIError", "AggregateError", "AbortError", "TimeoutError",
    "DOMException",
  ]),
  errorCode: new Set([
    "ECONNRESET", "ECONNREFUSED", "ECONNABORTED", "ETIMEDOUT", "EPIPE",
    "ERR_INVALID_ARG_TYPE", "ERR_OUT_OF_RANGE", "ERR_CANCELED",
  ]),
  method: new Set(["GET", "POST"]),
};
const DIAGNOSTIC_FIELDS = ["event", "stage", "status", "errorName", "errorCode", "method"];

export function safeDiagnosticValue(value, field) {
  if (field === "status") {
    return typeof value === "number" && Number.isFinite(value) ? Math.trunc(value) : null;
  }
  if (field && ENUMERATED[field]) return ENUMERATED[field].has(value) ? value : null;
  return null;
}

export function safeErrorName(error) {
  return ENUMERATED.errorName.has(error?.name) ? error.name : "Error";
}

export function safeErrorCode(error) {
  return ENUMERATED.errorCode.has(error?.code) ? error.code : null;
}

export function diagnosticEntry(entry, context) {
  const clean = { at: context.at, role: context.role, pid: context.pid };
  for (const field of DIAGNOSTIC_FIELDS) {
    if (field in entry) {
      const value = safeDiagnosticValue(entry[field], field);
      if (value !== null) clean[field] = value;
    }
  }
  return clean;
}
