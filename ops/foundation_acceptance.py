"""Fail-closed normalization and evidence gates for permanent Foundation acceptance."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from ops import foundation_inventory as inventory

HISTORICAL_SHA = "6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7"
SOURCE_SCHEMA = "0040_t173_numeric_money"
CANDIDATE_SCHEMA = "0046_f01_audit_integrity"
ORDINARY_SCHEMA = "0088_u05_confirmation_discovery"
RECEIPT_FILE = "foundation-full-receipt.json"
EXPECTED_COVERAGE = {
    "ordinary-db-core": "current-head-db-core",
    "ordinary-db-clinical": "current-head-db-clinical",
    "ordinary-stack": "current-head-stack",
    "historical": "immutable-0040-selected-nodes-on-isolated-postgres",
    "compat": "full-US1-US2-US3-six-successors-zero-skips",
}
PROVENANCE = {
    "ordinary-db-core": {"candidate_schema": ORDINARY_SCHEMA},
    "ordinary-db-clinical": {"candidate_schema": ORDINARY_SCHEMA},
    "ordinary-stack": {"candidate_schema": ORDINARY_SCHEMA},
    "historical": {
        "historical_sha": HISTORICAL_SHA,
        "historical_schema": SOURCE_SCHEMA,
    },
    "compat": {
        "source_sha": HISTORICAL_SHA,
        "source_schema": SOURCE_SCHEMA,
        "candidate_schema": CANDIDATE_SCHEMA,
    },
}
PROVENANCE_ENV = {
    "historical_sha": "CP_FOUNDATION_HISTORICAL_SHA",
    "historical_schema": "CP_FOUNDATION_HISTORICAL_SCHEMA",
    "source_sha": "CP_FOUNDATION_SOURCE_SHA",
    "source_schema": "CP_FOUNDATION_SOURCE_SCHEMA",
    "candidate_schema": "CP_FOUNDATION_CANDIDATE_SCHEMA",
}
DIAGNOSTICS = {
    "authorization-lock",
    "booking-races",
    "followup-races",
    "f01-cleanup",
    "f01-followup-lock",
    "f01-visit-lock",
    "f01-followup-context",
    "f01-pricing",
    "f01-pricing-races",
    "w3-checkin",
    "w3-checkin-races",
    "w3-receipt-boundary",
    "w3-queue-scope",
    "w3-intake",
    "w3-intake-races",
    "w3-admission-controls",
    "w3-admission-confirmations",
    "w3-admission",
    "w3-admission-races",
    "w3-queue-policy",
    "w3-placement-races",
    "w3-visits",
    "w3-visit-races",
    "w3-visit-bff",
    "w3-followup-decisions",
    "w3-legacy-source",
    "w3-cancel-replace",
    "w3-cancel-replace-races",
    "w3-reschedule",
    "w3-reschedule-races",
    "w3-bulk",
    "w3-bulk-races",
    "w3-reconciliation",
    "w3-day-review",
    "w3-cutoff-races",
    "w3-migration",
    "w3-migration-replay",
    "w3-operation-boundaries",
    "w3-boundary-security",
    "w4-file-persistence",
    "w4-file-migration",
    "w4-file-races",
    "w4-exports",
    "w4-export-races",
    "w4-notifications",
    "w4-notification-races",
    "w4-worker-races",
    "w4-db-security",
    "w4-db-migrations",
    "w4-db-invariants",
    "w4-db-lock-order",
    "w4-push-persistence",
    "w4-metrics",
    "w4-backend-interactions",
    "w4-preflight-cleanup",
    "w4-backend-security",
    "w4-staff-acceptance",
    "compat-us1",
    "compat-us2",
    "compat-us3",
    "wave5-us2",
    "wave5-us4",
    "wave5-us6",
}
BROWSER_DIAGNOSTICS = {
    "verify-us2-diagnostic": "wave5-us2",
    "verify-us4-diagnostic": "wave5-us4",
    "verify-us6-diagnostic": "wave5-us6",
}
US2_PAGINATION_LABELS = {
    "abort-handler-count",
    "first-response-count",
    "first-response-readable",
    "route-registered",
    "request-count",
    "handler-count",
    "cursor-present",
    "cursor-matches-first-response",
    "handler-cursor-matches-request",
    "gate-entered-before-release",
    "gate-released",
    "response-before-release",
    "response-count",
    "response-ok",
    "response-item-count",
    "response-terminal",
    "response-readable",
}


def us2_pagination_markers(lines: Iterable[str]) -> Iterator[str]:
    for raw in lines:
        line = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", raw).strip()
        marker = re.fullmatch(
            r"US2_PAGINATION (en|ar) ([a-z-]+)=(true|false|[0-9]{1,10})", line
        )
        if (
            marker
            and marker[2] in US2_PAGINATION_LABELS
            and marker[2].endswith("-count") == marker[3].isdigit()
        ):
            yield f"US2_PAGINATION {marker[1]} {marker[2]}={marker[3]}"


_R16_STAGES = (
    "status-apply",
    "lane-apply",
    "patient-apply",
    "patient-clear",
    "lane-clear",
    "status-clear",
)
_BROWSER_PHASES: dict[str, frozenset[str]] = {
    "US3_PHASE": frozenset(
        [
            "body-complete",
            "booked-fixture-begin",
            "booked-fixture-complete",
            "booking-exit-guards-disabled-controls",
            "exact-booking",
            "fixture-setup",
            "frozen-price-history",
            "interval-display-checks",
            "open-booking",
            "open-confirmation",
            "price-conflict",
            "slot-conflict",
            "source-conflict-fallback",
        ]
        + [f"r16-{stage}-verified" for stage in _R16_STAGES]
    ),
    "US4_PHASE": frozenset(
        [
            "cancel",
            "cross-day-reschedule",
            "emergency-intake",
            "fixture-setup",
            "followup-reschedule",
            "fresh-followup-session",
            "prebooked-checkin",
            "routine-fallback-intake",
            "routine-followup-intake",
            "stale-urgent-quote",
            "urgent-intake",
            "urgent-replacement",
            "urgent-same-day-move",
            "waiting-followup-cancel",
        ]
    ),
    "US5_PHASE": frozenset(
        [
            "admission-and-visit",
            "date-clearing",
            "detached-recovery",
            "doctor-approval-revoke",
            "doctor-panel-pending",
            "doctor-targeting",
            "exit-inventory",
            "explicit-sign-out",
            "extra-case-admission",
            "fixture-setup",
            "independent-lanes",
            "late-response-session-loss",
            "marker-matrix",
            "missed-turn",
            "offline-checking",
            "pagehide-bfcache",
            "pause-resume",
            "placement",
            "placement-after-admission",
            "stale-placement",
        ]
    ),
    "US6_PHASE": frozenset(
        [
            "admission-handoff-operational-completion",
            "bfcache-reauthorization",
            "c6-lost-response-and-replacement",
            "concurrent-doctor-overlap",
            "confirmed-extension-frozen-terms",
            "doctor-correction-history-reopen",
            "exceptional-cancellation",
            "extension-preflight",
            "extension-preflight-refresh-race",
            "gate-save-unknown",
            "historical-settlement-recovery",
            "loader-timeout-denial-late-response",
            "manager-parity-no-narrative",
            "older-active-reopen-arabic",
            "revocation-during-recovery",
            "source-decision-matrix",
            "stale-and-bad-reference",
            "stale-refresh-blocks-mutations",
            "terminal-gate-matrix",
            "terminal-gate-variants",
            "unsaved-edit-gate",
            "zulu-admitted",
            "zulu-booked",
            "zulu-cancelled",
            "zulu-completed",
            "zulu-default",
            "zulu-form",
            "zulu-held",
            "zulu-released",
            "zulu-start",
        ]
    ),
}
_BROWSER_AWAITS: dict[str, frozenset[str]] = {
    "US2_AWAIT": frozenset(
        [
            "back-to-family-directory",
            "bff-request",
            "browser-privacy-read",
            "context-cleanup",
            "current-facts-response",
            "distinct-family-search",
            "document-exit-native-history",
            "document-exit-reload",
            "document-exit-revoked-back",
            "document-exit-transport",
            "edit-response",
            "empty-directory-owner",
            "empty-directory-receptionist",
            "family-search-response",
            "full-document-exit",
            "history-appointment-response",
            "history-detail-navigation",
            "history-list-response",
            "history-patient-response",
            "history-visit-response",
            "late-logout-request",
            "late-registration-logout",
            "late-registration-replacement",
            "late-replacement-request",
            "lifecycle-response",
            "logout-transport",
            "open-first-patient",
            "open-saved-patient",
            "owner-activation",
            "owner-context",
            "owner-page",
            "patient-response-committed",
            "patient-response-release",
            "reception-context",
            "reception-page",
            "receptionist-invitation",
            "receptionist-second-patient",
            "register-response",
            "registration-history-back",
            "registration-history-forward",
            "registration-history-recovery",
            "registration-transport",
            "registry-cursor-keyboard-retry",
            "replacement-before-registration",
            "replacement-denial-response",
            "replacement-dispatch-held",
            "revision-conflict",
            "revision-patient-history",
            "revision-transport",
            "role-safe-lifecycle",
            "second-registration",
        ]
    ),
    "US3_AWAIT": frozenset(
        [
            "booked-collection-read",
            "booked-confirmed-focus",
            "booked-confirmed-text",
            "booked-detail-json",
            "booked-detail-response",
            "booked-post-confirm",
            "booked-post-exit-guards",
            "booked-post-first-abort",
            "booked-post-other-fulfill",
            "booked-post-reconcile-visible",
            "booked-post-replay-click",
            "booked-post-replay-fulfill",
            "booked-post-replay-response",
            "booked-post-transport",
            "booked-post-transport-json",
            "booked-post-unroute",
            "booked-price-visible",
            "booked-queue-read",
            "booked-receipt-json",
            "booking-exit-guard-link-enter",
            "booking-exit-guard-link-focus",
            "booking-exit-guard-locale-click",
            "booking-history-recovery",
            "calendar-identity-proof",
            "committed-booking-transport",
            "history-booking-committed",
            "history-booking-dispose",
            "history-booking-release",
            "interval-display-locale",
            "interval-display-restore-locale",
            "late-booking-committed",
            "late-booking-dispose",
            "late-booking-release",
            "late-booking-replacement",
            "narrow-calendar-intercepted",
            "narrow-calendar-transport",
            "narrow-calendar-unroute",
            "open-booked-post",
            "open-close-booking-click",
            "open-close-narrow-viewport",
            "open-close-restore-viewport",
            "open-interval-display",
            "open-readback",
            "open-receipt-continuity",
            "owner-activation",
            "owner-context",
            "owner-context-cleanup",
            "owner-page",
            "r16-browse-draft",
            "r16-calendar-refresh",
            "r16-refresh-slots-response",
            "receipt-continuity-after-change",
            "receipt-continuity-before-change",
            "receipt-continuity-calendar-date",
            "receipt-continuity-change-patient",
            "receipt-continuity-fill-search",
            "receipt-continuity-locale",
            "receipt-continuity-new-booking",
            "receipt-continuity-search-response",
            "receipt-continuity-select-patient",
            "receipt-continuity-submit-search",
            "reception-context",
            "reception-context-cleanup",
            "reception-page",
            "receptionist-invitation",
            "replacement-booking-unroute",
            "replacement-denial-response",
            "replacement-dispatch-held",
            "replacement-dispatch-release",
            "replacement-during-recovery",
            "replacement-facts-response",
            "replacement-final-release",
            "followup-prerequisites-owner",
            "followup-prerequisites-receptionist",
        ]
        + [f"r16-{stage}-response" for stage in _R16_STAGES]
        + [f"r16-{stage}-action" for stage in _R16_STAGES]
    ),
    "US4_AWAIT": frozenset(
        [
            "owner-activation",
            "owner-context",
            "owner-page",
            "reception-context",
            "reception-page",
            "receptionist-invitation",
        ]
    ),
}
_BROWSER_AWAIT_STATES: dict[str, frozenset[str]] = {
    "US2_AWAIT": frozenset(["begin", "end"]),
    "US3_AWAIT": frozenset(["begin", "end", "reject"]),
    "US4_AWAIT": frozenset(["begin", "end", "reject"]),
}
_BFCACHE_REASONS = frozenset(
    [
        "masked",
        "redacted",
        "response-cache-control-no-store",
        "response-cache-control-no-store-with-js-network-request",
        "unavailable",
    ]
)


def _approved_browser_marker(line: str) -> bool:
    parts = line.split(" ")
    kind = parts[0]
    if kind in {
        "BFCACHE_NATIVE_RESTORED",
        "BFCACHE_NATIVE_NOT_RESTORED_UNVERIFIED",
        "BFCACHE_NATIVE_FILE_ABSENT",
    }:
        return len(parts) == 1
    if len(parts) < 2:
        return False
    value = parts[1]
    if kind in _BROWSER_PHASES:
        return len(parts) == 2 and value in _BROWSER_PHASES[kind]
    if kind in _BROWSER_AWAITS:
        if value not in _BROWSER_AWAIT_STATES[kind] or len(parts) < 3:
            return False
        if parts[2] not in _BROWSER_AWAITS[kind]:
            return False
        if value == "begin":
            return len(parts) == 3
        return len(parts) == 4 and re.fullmatch(r"ms=[0-9]+", parts[3]) is not None
    if kind == "US5_BFCACHE":
        return len(parts) == 2 and value in {
            "persisted-pageshow-observed",
            "not-restored",
        }
    if kind == "BFCACHE_NATIVE_FILE_LINES":
        return len(parts) == 2 and parts[1].isdigit()
    if kind == "BFCACHE_NATIVE_REASON":
        return len(parts) == 2 and value in _BFCACHE_REASONS
    return False


def browser_marker_lines(lines: Iterable[str]) -> Iterator[str]:
    """Yield only explicit-allowlist browser markers, emitted verbatim.

    A line publishes only when its kind, phase/await/reason value and
    shape match the approved inventory exactly. Grammar-shaped but
    unapproved values (including credential-shaped hex) are dropped,
    never echoed, so publication validates before anything is printed.
    Publication is observational only: it cannot turn a failed run into
    a successful one.
    """
    for raw in lines:
        line = re.sub(r"\x1b\[[0-9;]*m|\x1b\[[0-?]*[ -/]*[@-~]", "", raw).strip()
        if _approved_browser_marker(line):
            yield line


def browser_failure_projection(lines: Iterable[str], story: str) -> Iterator[str]:
    """Yield the sanitized failure projection for one browser story.

    Structured fields only: allowlisted phase/await values, a fixed
    category vocabulary, and numeric source locations. Arbitrary log
    text never reaches the projection.
    """
    if story not in {"us2", "us4", "us6"}:
        raise ValueError("invalid browser diagnostic story")
    rows = list(lines)
    phase = stage = state = "unavailable"
    category = "runner-or-unclassified"
    locations: list[str] = []
    filename = f"wave5-{story}.spec.ts"
    for raw in rows:
        line = re.sub(r"\x1b\[[0-9;]*m|\x1b\[[0-?]*[ -/]*[@-~]", "", raw).strip()
        marker = re.fullmatch(r"(US[34]_PHASE|US6_PHASE) (\S+)", line)
        if marker and marker.group(2) in _BROWSER_PHASES.get(
            marker.group(1), frozenset()
        ):
            phase = marker.group(2)
        marker = re.fullmatch(r"US4_AWAIT (\S+) (\S+)(?: ms=[0-9]+)?", line)
        if (
            marker
            and marker.group(1) in _BROWSER_AWAIT_STATES["US4_AWAIT"]
            and marker.group(2) in _BROWSER_AWAITS["US4_AWAIT"]
        ):
            state, stage = marker.group(1), marker.group(2)
        if re.match(r"(?:TimeoutError:|Test timeout [0-9]+ms exceeded)", line):
            category = "timeout"
        elif category == "runner-or-unclassified" and re.match(
            r"Error: expect\(", line
        ):
            category = "assertion"
        elif category == "runner-or-unclassified" and re.match(r"Error:", line):
            category = "test-error"
        match = re.fullmatch(
            r"at .*[/\\]"
            + re.escape(filename)
            + r":([1-9][0-9]{0,3}):([1-9][0-9]{0,2})\)?",
            line,
        )
        if match and len(locations) < 2:
            locations.append(f"{filename}:{match.group(1)}:{match.group(2)}")
    location = locations[0] if locations else "unavailable"
    if story == "us4":
        yield (
            f"US4 failure: phase={phase} await={stage} await_state={state} "
            f"category={category} location={location}"
        )
        yield (
            us4_capture_failure_marker(rows) or "US4 capture failure detail unavailable"
        )
    elif story == "us6":
        yield (
            f"US6 failure: phase={phase} category={category} location={location} "
            f"caller={locations[1] if len(locations) > 1 else 'unavailable'}"
        )
    else:
        yield f"US2 failure: category={category} location={location}"


_U04_APPOINTMENT_WITNESSES = frozenset(
    [
        "appointment-number",
        "appointment-status",
        "service-date",
        "appointment-id",
        "change-heading",
    ]
)
_U04_INTAKE_WITNESSES = frozenset(
    [
        "presence",
        "confirm-attendance",
        "quote-context",
        "patient-context",
        "intake-mode",
    ]
)
_U04_MOVE_WITNESSES = frozenset(
    [
        "frozen-deadline",
        "extension-deadline",
        "destination-date",
        "selected-slot",
        "move-reason",
        "confirm-move",
    ]
)
_U04_CAPTURE_WITNESSES = {
    "u04-intake-ready": _U04_INTAKE_WITNESSES | {"net-quote", "net-value"},
    "u04-intake": _U04_INTAKE_WITNESSES
    | {"quote-heading", "request-quote", "selected-slot"},
    "u04-urgent-quoted": _U04_INTAKE_WITNESSES
    | {"net-quote", "net-value", "selected-slot"},
    "u04-change-panel": _U04_APPOINTMENT_WITNESSES
    | {"refresh-details", "cancel-heading", "move-heading", "replacement-heading"},
    "u04-replacement-ready": frozenset(
        [
            "replacement-reason",
            "typed-confirmation",
            "presence",
            "confirm-replacement",
            "net-quote",
        ]
    ),
    "u04-change-unknown": _U04_APPOINTMENT_WITNESSES
    | {"unknown-notice", "disabled-cancel-reason", "disabled-cancel", "reconcile"},
    "u04-cross-day-confirmed": _U04_APPOINTMENT_WITNESSES
    | {"confirmation", "fresh-attendance", "close-change"},
    "u04-followup-move-ready": _U04_MOVE_WITNESSES,
    "u04-followup-reconfirmed": _U04_MOVE_WITNESSES,
    "u04-followup-refresh": _U04_APPOINTMENT_WITNESSES
    | {
        "conflict-notice",
        "refresh-details",
        "reset-destination",
        "reset-slot",
        "reset-reason",
        "disabled-confirm-move",
    },
}
_U04_CAPTURE_WITNESS_STAGES = frozenset(
    [
        "witness-lookup",
        "viewport",
        "content-measure",
        "content-viewport",
        "content-style",
        "ancestor-clip",
        "occlusion",
        "content-empty",
        "bounds",
        "ink-regions",
        "ink",
    ]
)
_U04_CAPTURE_VIEW_STAGES = _U04_CAPTURE_WITNESS_STAGES | frozenset(
    [
        "resize",
        "fonts",
        "witness-config",
        "verify-before",
        "required-fit",
        "scroll",
        "settle",
        "verify-aligned",
        "measured-view",
        "safety",
        "overflow",
        "locale-direction",
        "screenshot",
        "png-signature",
        "png-dimensions",
        "verify-after",
        "geometry-stability",
        "decode",
        "write-png",
    ]
)
_U04_CAPTURE_NONVIEW_STAGES = frozenset(
    [
        "state-identity",
        "locale",
        "storage",
        "original-viewport",
        "manifest-write",
        "manifest-read",
        "manifest-count",
        "manifest-hash",
        "restore",
    ]
)


def _valid_u04_capture_fields(marker: re.Match[str]) -> bool:
    state, locale, view, stage, witness = marker.groups()
    if state not in _U04_CAPTURE_WITNESSES:
        return False
    if locale == "en" and state == "u04-change-unknown":
        return False
    if locale == "none" and stage not in {"state-identity", "locale"}:
        return False
    if stage in _U04_CAPTURE_VIEW_STAGES:
        if view == "none":
            return False
    elif stage not in _U04_CAPTURE_NONVIEW_STAGES or view != "none":
        return False
    if stage in _U04_CAPTURE_WITNESS_STAGES:
        return witness in _U04_CAPTURE_WITNESSES[state]
    return witness == "none"


def us4_capture_failure_marker(lines: Iterable[str]) -> str | None:
    """Project exactly one bounded marker; absent or ambiguous evidence stays unavailable."""
    confirmed = None
    for raw in lines:
        line = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", raw).strip()
        if "U04_CAPTURE_FAILURE" not in line:
            continue
        marker = re.fullmatch(
            r"U04_CAPTURE_FAILURE state=([a-z0-9-]+) locale=(en|ar|none) "
            r"view=([0-6]|none) stage=([a-z-]+) witness=([a-z-]+)",
            line,
        )
        if confirmed is not None or not marker or not _valid_u04_capture_fields(marker):
            return None
        confirmed = marker[0]
    return confirmed


def _require(env: dict[str, str], key: str, pattern: str) -> str:
    value = env.get(key, "")
    if not re.fullmatch(pattern, value, flags=re.ASCII):
        raise ValueError(f"invalid {key}")
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    item = {}
    for key, value in pairs:
        if key in item:
            raise ValueError("duplicate JSON field")
        item[key] = value
    return item


def _read_json(path: Path, max_bytes: int = 8192) -> object:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > max_bytes:
        raise ValueError("missing, linked or oversized JSON evidence")
    try:
        return json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
    except (OSError, UnicodeError, ValueError) as error:
        raise ValueError("invalid JSON evidence") from error


def github_context(env: dict[str, str]) -> dict:
    """Bind every receipt to the actual checked-out workflow run and PR merge."""
    event = _require(env, "GITHUB_EVENT_NAME", r"(push|pull_request|workflow_dispatch)")
    ref = _require(
        env, "GITHUB_REF", r"refs/(heads/[A-Za-z0-9._/&-]+|pull/[1-9][0-9]*/merge)"
    )
    sha = _require(env, "GITHUB_SHA", r"[0-9a-f]{40}")
    run_id = _require(env, "GITHUB_RUN_ID", r"[1-9][0-9]*")
    attempt = _require(env, "GITHUB_RUN_ATTEMPT", r"[1-9][0-9]*")
    repository = _require(env, "GITHUB_REPOSITORY", r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
    workflow = env.get("GITHUB_WORKFLOW_REF", "")
    workflow_prefix = f"{repository}/.github/workflows/foundation.yml@"
    if not workflow.startswith(workflow_prefix):
        raise ValueError("unverified Foundation workflow identity")
    if event == "push" and ref != "refs/heads/development":
        raise ValueError("unexpected push ref")
    if event == "workflow_dispatch" and not ref.startswith("refs/heads/"):
        raise ValueError("dispatch requires an actual branch")

    pr = None
    if event == "pull_request":
        match = re.fullmatch(r"refs/pull/([1-9][0-9]*)/merge", ref)
        if not match:
            raise ValueError("expected current pull-request merge ref")
        event_path = Path(env.get("GITHUB_EVENT_PATH", ""))
        document = _read_json(event_path, 1024 * 1024)
        if not isinstance(document, dict):
            raise ValueError("invalid pull-request event")
        payload = document.get("pull_request")
        if not isinstance(payload, dict) or type(payload.get("number")) is not int:
            raise ValueError("invalid pull-request identity")
        head = payload.get("head")
        base = payload.get("base")
        if not isinstance(head, dict) or not isinstance(base, dict):
            raise ValueError("missing pull-request heads")
        head_ref = _require(env, "GITHUB_HEAD_REF", r"[A-Za-z0-9._/&-]+")
        base_ref = _require(env, "GITHUB_BASE_REF", r"[A-Za-z0-9._/&-]+")
        if (
            payload["number"] != int(match.group(1))
            or head.get("ref") != head_ref
            or base.get("ref") != base_ref
            or not re.fullmatch(r"[0-9a-f]{40}", head.get("sha", ""))
            or not re.fullmatch(r"[0-9a-f]{40}", base.get("sha", ""))
        ):
            raise ValueError("pull-request event/ref mismatch")
        workflow_refs = {ref, f"refs/heads/{base_ref}"}
        head_repo = head.get("repo")
        if isinstance(head_repo, dict) and head_repo.get("full_name") == repository:
            workflow_refs.add(f"refs/heads/{head_ref}")
        if workflow[len(workflow_prefix) :] not in workflow_refs:
            raise ValueError("unverified pull-request workflow source")
        pr = {
            "number": payload["number"],
            "head_ref": head_ref,
            "head_sha": head["sha"],
            "base_ref": base_ref,
            "base_sha": base["sha"],
        }
    elif ref.startswith("refs/pull/"):
        raise ValueError("pull-request merge ref requires pull-request event")
    elif workflow != workflow_prefix + ref:
        raise ValueError("workflow ref does not match checked-out branch")

    return {
        "event": event,
        "ref": ref,
        "sha": sha,
        "run_id": run_id,
        "attempt": attempt,
        "repository": repository,
        "workflow": workflow,
        "pr": pr,
    }


def validate_request(env: dict[str, str]) -> dict[str, str]:
    """Normalize only approved, mutually exclusive Foundation invocation modes."""
    if env.get("INPUT_ORDINARY_PROFILE_SHA") or env.get("INPUT_ORDINARY_PARTITION_SHA"):
        raise ValueError("experimental Foundation modes are not supported")
    context = github_context(env)
    diagnostic = env.get("INPUT_POSTGRES_DIAGNOSTIC", "") or "full"
    if diagnostic not in DIAGNOSTICS | {"full"}:
        raise ValueError("unknown PostgreSQL diagnostic selection")
    for key in (
        "INPUT_B04_SPIKE",
        "INPUT_T133_TERMINAL",
        "INPUT_NATIVE_EVIDENCE_TRANSFER",
    ):
        if env.get(key, "") not in ("", "true", "false"):
            raise ValueError(f"invalid {key}")
    spike = env.get("INPUT_B04_SPIKE") == "true"
    terminal = env.get("INPUT_T133_TERMINAL") == "true"
    native_evidence = env.get("INPUT_NATIVE_EVIDENCE_TRANSFER") == "true"
    native_sha = env.get("INPUT_NATIVE_EVIDENCE_SHA", "")
    terminal_sha = env.get("INPUT_T133_SHA", "")
    if (
        (spike and terminal)
        or (diagnostic != "full" and (spike or terminal or terminal_sha))
        or (native_evidence and (spike or terminal or diagnostic != "full"))
    ):
        raise ValueError("conflicting Foundation modes")
    if terminal:
        if terminal_sha != context["sha"]:
            raise ValueError("T133 must target the exact executing SHA")
        if (
            context["repository"] != "ahmedali5696/care-pulse-3"
            or context["ref"] != "refs/heads/feature/wave-2-booking-and-scheduling"
        ):
            raise ValueError("T133 requires the authorized legacy repository and ref")
    elif terminal_sha:
        raise ValueError("T133 SHA without terminal mode")
    if context["event"] != "workflow_dispatch" and (
        diagnostic != "full" or spike or terminal or terminal_sha or native_evidence
    ):
        raise ValueError("nonstandard Foundation mode requires manual dispatch")
    if native_evidence:
        if (
            native_sha != context["sha"]
            or context["attempt"] != "1"
            or context["repository"] != "ahmedali5696/care-pulse-3"
            or context["ref"] != "refs/heads/feature/wave-5-frontend-and-e2e"
        ):
            raise ValueError(
                "U04 native evidence requires the authorized repository, ref, exact SHA and first attempt"
            )
    elif native_sha:
        raise ValueError("U04 native evidence SHA without enabled transfer")
    if diagnostic in BROWSER_DIAGNOSTICS.values() and (
        context["repository"] != "ahmedali5696/care-pulse-3"
        or context["ref"] != "refs/heads/feature/wave-5-frontend-and-e2e"
    ):
        raise ValueError(
            "browser diagnostic requires the authorized repository and ref"
        )

    mode = (
        "b04-spike"
        if spike
        else "t133"
        if terminal
        else "compat-diagnostic"
        if diagnostic.startswith("compat-")
        else "browser-diagnostic"
        if diagnostic in BROWSER_DIAGNOSTICS.values()
        else "postgres-diagnostic"
        if diagnostic != "full"
        else "full"
    )
    return {
        "mode": mode,
        "matrix": json.dumps(
            list(EXPECTED_COVERAGE) if mode == "full" else ["standard"],
            separators=(",", ":"),
        ),
        "candidate_sha": context["sha"],
        "run_id": context["run_id"],
        "attempt": context["attempt"],
        "repository": context["repository"],
        "workflow": context["workflow"],
        "native_evidence_transfer": "true" if native_evidence else "false",
    }


def _receipt(context: dict, lane: str, report_evidence: dict) -> dict:
    return {
        "schema": 3,
        "kind": "FOUNDATION_FULL_LANE",
        "context": context,
        "lane": lane,
        "coverage": EXPECTED_COVERAGE[lane],
        "statuses": {"execution": "PASS", "tests": "PASS", "skipped": 0},
        "cleanup": "verified-scoped-teardown",
        "provenance": PROVENANCE[lane],
        "reports": report_evidence,
    }


def _safe_path(path: Path) -> None:
    """Refuse symlinks, including an existing ancestor of an evidence path."""
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError("symlink evidence path")


def seal(path: Path, env: dict[str, str]) -> dict:
    """Seal evidence only from a verified successful lane's terminal cleanup."""
    context = github_context(env)
    lane = env.get("CP_FOUNDATION_LANE", "")
    if (
        lane not in EXPECTED_COVERAGE
        or env.get("CP_FOUNDATION_MODE") != "full"
        or env.get("CP_BROWSER_DIAGNOSTIC")
        or validate_request(env)["mode"] != "full"
    ):
        raise ValueError("not a full acceptance lane")
    expected = {
        "CP_FOUNDATION_EXECUTION": "PASS",
        "CP_FOUNDATION_TESTS": "PASS",
        "CP_FOUNDATION_ZERO_SKIPS": "true",
        "CP_FOUNDATION_CLEANUP": "PASS",
        "CP_FOUNDATION_COVERAGE": EXPECTED_COVERAGE[lane],
        "CP_FOUNDATION_CLEANUP_VERIFIED": "1",
        "CP_FOUNDATION_COVERAGE_VERIFIED": "1",
        **{PROVENANCE_ENV[field]: value for field, value in PROVENANCE[lane].items()},
    }
    for key, value in expected.items():
        if env.get(key) != value:
            raise ValueError(f"unverified terminal lane evidence: {key}")
    if path.name != RECEIPT_FILE or not path.parent.is_dir():
        raise ValueError("invalid receipt destination")
    _safe_path(path)
    report_evidence = json.loads(
        env.get("CP_FOUNDATION_REPORT_EVIDENCE", ""), object_pairs_hook=_unique_object
    )
    inventory.validate_evidence(lane, report_evidence)
    receipt = _receipt(context, lane, report_evidence)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")
    return receipt


def _identical(actual: object, expected: object) -> bool:
    """Compare JSON types strictly (JSON true must not equal numeric 1)."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _identical(actual[key], value) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _identical(x, y) for x, y in zip(actual, expected)
        )
    return actual == expected


def aggregate(root: Path, env: dict[str, str]) -> None:
    """Reject incomplete, duplicate, mixed-run or unverified full-lane evidence."""
    context = github_context(env)
    required = {
        "INPUT_RESULT": "success",
        "LANES_RESULT": "success",
        "NORMALIZED_MODE": "full",
        "CANDIDATE_SHA": context["sha"],
        "COMMON_RUN_ID": context["run_id"],
        "COMMON_ATTEMPT": context["attempt"],
        "COMMON_REPOSITORY": context["repository"],
        "COMMON_WORKFLOW": context["workflow"],
    }
    for key, value in required.items():
        if env.get(key) != value:
            raise ValueError(f"missing or mismatched aggregate dependency: {key}")

    _safe_path(root)
    if not root.is_dir():
        raise ValueError("missing receipt directory")
    expected_dirs = {
        (
            f"foundation-full-{context['run_id']}-{context['attempt']}-"
            f"{context['sha']}-{lane}"
        ): lane
        for lane in EXPECTED_COVERAGE
    }
    actual_dirs = {entry.name: entry for entry in root.iterdir()}
    if actual_dirs.keys() != expected_dirs.keys():
        raise ValueError("missing, duplicate or unexpected lane artifact")
    for name, lane in expected_dirs.items():
        directory = actual_dirs[name]
        _safe_path(directory)
        if not directory.is_dir():
            raise ValueError("invalid lane artifact directory")
        files = list(directory.iterdir())
        if len(files) != 1 or files[0].name != RECEIPT_FILE:
            raise ValueError("unexpected or missing lane receipt")
        _safe_path(files[0])
        evidence = _read_json(files[0])
        if not isinstance(evidence, dict) or "reports" not in evidence:
            raise ValueError("missing lane report evidence")
        inventory.validate_evidence(lane, evidence["reports"])
        if not _identical(evidence, _receipt(context, lane, evidence["reports"])):
            raise ValueError(
                "incorrect receipt context, coverage, provenance or cleanup"
            )


def _assert_checkout_sha(sha: str) -> None:
    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("unable to verify checked-out commit") from error
    if head != sha:
        raise ValueError("checked-out commit differs from workflow SHA")


def _publish_acceptance(env: dict[str, str]) -> None:
    """Report acceptance only after every receipt and dependency is verified."""
    context = github_context(env)
    destination = Path(env.get("GITHUB_STEP_SUMMARY", ""))
    if not env.get("GITHUB_STEP_SUMMARY") or not destination.parent.is_dir():
        raise ValueError("missing acceptance summary destination")
    _safe_path(destination)
    lines = [
        "### Full Foundation acceptance",
        f"- Tested github.sha: `{context['sha']}`",
        f"- Event/ref: `{context['event']}` / `{context['ref']}`",
        f"- Repository/workflow: `{context['repository']}` / `{context['workflow']}`",
        f"- Run/attempt: `{context['run_id']}` / `{context['attempt']}`",
        (
            f"- Ordinary ({ORDINARY_SCHEMA}, including B-12, B-11, B-14, B-15, B-13, B-16, B-17, B-18, B-19 and B-20; T070-T071 cross-operation verification): "
            f"DB core ({sum(inventory.REPORT_COUNTS['ordinary-db-core'].values())}), "
            f"DB clinical ({sum(inventory.REPORT_COUNTS['ordinary-db-clinical'].values())}), "
            f"stack ({sum(inventory.REPORT_COUNTS['ordinary-stack'].values())}); "
            "historical (163 at 0040), compatibility (44 Python + 11 Web, 0040 to 0046): verified"
        ),
        "- Five current-attempt receipts, exact report inventory, zero mandatory skips, scoped cleanup, artifact digests: verified",
    ]
    if context["pr"] is not None:
        pr = context["pr"]
        lines.extend(
            [
                f"- PR head: `{pr['head_ref']}` / `{pr['head_sha']}`",
                f"- PR base: `{pr['base_ref']}` / `{pr['base_sha']}`",
            ]
        )
    with destination.open("a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")
    print(
        f"FOUNDATION_FULL_ACCEPTED sha={context['sha']} "
        f"run={context['run_id']} attempt={context['attempt']}"
    )


def main(argv: list[str], env: dict[str, str]) -> None:
    if len(argv) == 3 and argv[0] == "browser-failure-projection":
        try:
            lines = (
                Path(argv[2]).read_text(encoding="utf-8", errors="replace").splitlines()
            )
        except OSError:
            lines = []
        for projection in browser_failure_projection(lines, argv[1]):
            print(projection)
    elif len(argv) == 3 and argv[0] == "publish-browser-markers":
        for source in (Path(argv[1]), Path(argv[2])):
            try:
                lines = source.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                continue
            for marker in browser_marker_lines(lines):
                print(marker)
    elif argv == ["validate-request"]:
        result = validate_request(env)
        _assert_checkout_sha(result["candidate_sha"])
        output_path = env.get("GITHUB_OUTPUT", "")
        if output_path:
            destination = Path(output_path)
            _safe_path(destination)
            with destination.open("a", encoding="utf-8") as stream:
                stream.write(
                    "".join(f"{key}={value}\n" for key, value in result.items())
                )
        else:
            print(json.dumps(result, sort_keys=True))
    elif len(argv) == 2 and argv[0] == "seal":
        _assert_checkout_sha(github_context(env)["sha"])
        receipt = seal(Path(argv[1]), env)
        print(
            f"FOUNDATION_SEALED lane={receipt['lane']} sha={receipt['context']['sha']}"
        )
    elif len(argv) == 2 and argv[0] == "aggregate":
        aggregate(Path(argv[1]), env)
        _assert_checkout_sha(env["GITHUB_SHA"])
        _publish_acceptance(env)
    elif len(argv) == 3 and argv[0] == "verify-coverage":
        if (
            env.get("CP_FOUNDATION_MODE") != "full"
            or env.get("CP_FOUNDATION_LANE") != argv[1]
        ):
            raise ValueError("coverage verification requires its full lane")
        _assert_checkout_sha(github_context(env)["sha"])
        print(
            json.dumps(
                inventory.collect(argv[1], Path(argv[2])),
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    elif len(argv) == 2 and argv[0] in BROWSER_DIAGNOSTICS:
        selector = BROWSER_DIAGNOSTICS[argv[0]]
        story = selector[-3:].upper()
        context = github_context(env)
        if (
            env.get("CP_FOUNDATION_MODE") != "browser-diagnostic"
            or env.get("CP_FOUNDATION_LANE") != "standard"
            or env.get("CP_BROWSER_DIAGNOSTIC") != selector
            or context["event"] != "workflow_dispatch"
            or env.get("CP_NATIVE_EVIDENCE_TRANSFER", "false") != "false"
            or env.get("CP_NATIVE_EVIDENCE_PUBLIC_KEY")
            or env.get("CP_ENV") != "test"
            or env.get("CP_SYNTHETIC_TEST_PROFILE") != "true"
            or env.get("CP_CI_PROJECT")
            != f"carepulse-ci-{context['run_id']}-{context['attempt']}"
            or env.get("CP_B04_SPIKE", "false") != "false"
            or env.get("CP_T133_MODE", "false") != "false"
            or env.get("CP_T133_SHA")
            or env.get("CP_POSTGRES_DIAGNOSTIC", "") not in {"", "full"}
            or env.get("CP_COMPAT_DIAGNOSTIC")
            or env.get("CP_FOUNDATION_RECEIPT_PATH")
        ):
            raise ValueError(
                f"{story} report verification requires isolated browser diagnostic"
            )
        validate_request({**env, "INPUT_POSTGRES_DIAGNOSTIC": selector})
        _assert_checkout_sha(context["sha"])
        report = Path(argv[1])
        if not env.get("RUNNER_TEMP") or report != (
            Path(env["RUNNER_TEMP"])
            / "foundation-ci-private"
            / "foundation-results"
            / f"{selector}.xml"
        ):
            raise ValueError(
                f"{story} report requires the private diagnostic report path"
            )
        inventory.verify_browser_diagnostic(report, selector)
        print(
            f"PASS {story} diagnostic exact case identity, 1 passed, zero skips (before scoped cleanup)"
        )
    else:
        raise ValueError(
            "usage: validate-request | verify-coverage <lane> <folder> | verify-us2-diagnostic <report> | verify-us4-diagnostic <report> | verify-us6-diagnostic <report> | seal <receipt-path> | aggregate <download-root>"
        )


if __name__ == "__main__":
    try:
        main(sys.argv[1:], dict(os.environ))
    except (OSError, ValueError, TypeError) as error:
        raise SystemExit(f"FAIL Foundation acceptance: {error}") from None
