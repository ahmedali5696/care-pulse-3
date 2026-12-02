"""Public in-app projection allowlist and committed logical alert metadata.

The actual-worker definer derives source provenance and selects recipients
under the authority lock; no caller supplies recipients or source payload.
"""

from datetime import date
from typing import Literal
from uuid import UUID

NotificationType = Literal[
    "DOCTOR_ATTENDANCE",
    "RECEPTIONIST_ADMISSION",
    "RECEPTIONIST_REVIEW",
    "OPERATIONAL_UPDATE",
]

_ATTENDANCE = frozenset({"PATIENT_CHECKED_IN", "APPOINTMENT_INTAKE"})
_REVIEW = frozenset(
    {
        "DOCTOR_CANCELLED_APPOINTMENT",
        "DOCTOR_RESCHEDULED_APPOINTMENT",
        "VISIT_EXAMINATION_CANCELLED",
    }
)
_OPERATIONAL = _ATTENDANCE | frozenset(
    {
        "APPOINTMENT_ADMITTED",
        "DOCTOR_PAUSE_CHANGED",
        "APPOINTMENT_CANCELLED",
        "APPOINTMENT_RESCHEDULED",
        "VISIT_EXAMINATION_COMPLETED",
        "APPOINTMENT_MARKED_NO_SHOW",
    }
)
_REQUIRED = frozenset(
    {
        "event_id",
        "notification_id",
        "type",
        "aggregate_type",
        "aggregate_id",
        "revision",
        "origin_role",
    }
)
_OPTIONAL = frozenset({"service_date", "status"})
_STATUSES = frozenset(
    {
        "Booked",
        "Waiting",
        "In Examination",
        "Completed",
        "Cancelled",
        "No-show",
        "PAUSED",
        "AVAILABLE",
    }
)


def notification_type(
    source_type: str, origin_role: str, recipient_role: str
) -> NotificationType | None:
    """The role-specific alert classification of an already authorized source."""
    if recipient_role not in ("DOCTOR_OWNER", "RECEPTIONIST") or origin_role not in (
        "DOCTOR_OWNER",
        "RECEPTIONIST",
        "SYSTEM",
    ):
        return None
    if source_type in _REVIEW:
        if recipient_role == "RECEPTIONIST" and origin_role == "DOCTOR_OWNER":
            return "RECEPTIONIST_REVIEW"
        return None
    if (
        source_type in ("APPOINTMENT_CANCELLED", "APPOINTMENT_RESCHEDULED")
        and origin_role == "DOCTOR_OWNER"
    ):
        return None
    if source_type in _ATTENDANCE and recipient_role == "DOCTOR_OWNER":
        return "DOCTOR_ATTENDANCE"
    if source_type == "APPOINTMENT_ADMITTED" and recipient_role == "RECEPTIONIST":
        return "RECEPTIONIST_ADMISSION"
    return "OPERATIONAL_UPDATE" if source_type in _OPERATIONAL else None


def _canonical_uuid(raw: object) -> bool:
    try:
        return isinstance(raw, str) and str(UUID(raw)) == raw
    except ValueError:
        return False


def safe_notification_projection(payload: dict) -> dict:
    """Refuse malformed or non-operational stored content at disclosure."""
    if (
        not isinstance(payload, dict)
        or not _REQUIRED <= payload.keys() <= _REQUIRED | _OPTIONAL
    ):
        raise ValueError("Invalid notification projection")
    if not all(
        _canonical_uuid(payload[key])
        for key in ("event_id", "notification_id", "aggregate_id")
    ):
        raise ValueError("Invalid notification reference")
    if not all(
        isinstance(payload.get(key), str)
        for key in ("type", "aggregate_type", "origin_role", "status")
    ):
        raise ValueError("Invalid notification projection")
    if (
        payload["type"] not in _ATTENDANCE | _REVIEW | _OPERATIONAL
        or payload["aggregate_type"] not in ("APPOINTMENT", "DOCTOR_CONTROL")
        or payload["origin_role"] not in ("DOCTOR_OWNER", "RECEPTIONIST", "SYSTEM")
        or type(payload["revision"]) is not int
        or payload["revision"] < 0
        or payload.get("status") not in _STATUSES
    ):
        raise ValueError("Invalid notification projection")
    if payload["type"] == "DOCTOR_PAUSE_CHANGED":
        if (
            payload["aggregate_type"] != "DOCTOR_CONTROL"
            or "service_date" in payload
            or payload["status"] not in ("PAUSED", "AVAILABLE")
        ):
            raise ValueError("Invalid notification control")
    else:
        service_day = payload.get("service_date")
        if (
            payload["aggregate_type"] != "APPOINTMENT"
            or payload["status"] in ("PAUSED", "AVAILABLE")
            or not isinstance(service_day, str)
            or date.fromisoformat(service_day).isoformat() != service_day
        ):
            raise ValueError("Invalid notification service date")
    return payload.copy()


def push_eligible(kind: NotificationType | None, recipient_role: str) -> bool:
    """Only an authorized Doctor's committed attendance alert may initiate push."""
    return kind == "DOCTOR_ATTENDANCE" and recipient_role == "DOCTOR_OWNER"


def sound_eligible(kind: NotificationType | None, recipient_role: str) -> bool:
    """Stable logical metadata; Wave 5 deduplicates replay and gates playback."""
    return push_eligible(kind, recipient_role) or (
        recipient_role == "RECEPTIONIST"
        and kind in ("RECEPTIONIST_ADMISSION", "RECEPTIONIST_REVIEW")
    )
