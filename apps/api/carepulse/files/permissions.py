"""D-10 class and actor decisions, independent of file delivery."""

from uuid import UUID

from carepulse.config import FilePolicy
from carepulse.files.tables import (
    ATTACHMENT_CLASSES,
    PATIENT_ONLY_CLASSES,
    RECEPTIONIST_ORIGINAL_CLASSES,
)
from carepulse.identity.authorization import AuthorizedStaff


def can_attach(
    actor: AuthorizedStaff,
    policy: FilePolicy,
    attachment_class: str,
    visit_id: UUID | None,
) -> bool:
    return (
        actor.role in {"DOCTOR_OWNER", "RECEPTIONIST"}
        and attachment_class in ATTACHMENT_CLASSES
        and attachment_class in policy.allowed_classes
        and (visit_id is not None or attachment_class in PATIENT_ONLY_CLASSES)
    )


def can_read_original(
    actor: AuthorizedStaff, attachment_class: str, state: str
) -> bool:
    return (
        state == "CLEAN"
        and attachment_class in ATTACHMENT_CLASSES
        and (
            actor.role == "DOCTOR_OWNER"
            or (
                actor.role == "RECEPTIONIST"
                and attachment_class in RECEPTIONIST_ORIGINAL_CLASSES
            )
        )
    )


def can_read_attachment_metadata(
    actor: AuthorizedStaff, attachment_class: str, state: str, uploader_id: UUID
) -> bool:
    return attachment_class in ATTACHMENT_CLASSES and (
        actor.role == "DOCTOR_OWNER"
        or (
            actor.role == "RECEPTIONIST"
            and (
                actor.staff_id == uploader_id
                or can_read_original(actor, attachment_class, state)
            )
        )
    )


def can_export_patient(actor: AuthorizedStaff) -> bool:
    return actor.role in {"DOCTOR_OWNER", "RECEPTIONIST"}
