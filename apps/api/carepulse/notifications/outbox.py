"""Bounded actual-worker invocation of B-23 notification capabilities."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

_CONSUMER = "IN_APP"
_LOG = logging.getLogger(__name__)
FailureCategory = Literal["PUBLICATION_FAILED", "INVALID_SOURCE"]


@dataclass(frozen=True, slots=True)
class NotificationPolicy:
    lease_seconds: int
    max_attempts: int
    retry_seconds: int

    def __post_init__(self) -> None:
        for number in (self.lease_seconds, self.max_attempts, self.retry_seconds):
            if type(number) is not int or not 0 < number <= 2_147_483_647:
                raise ValueError("Invalid notification delivery policy")


@dataclass(frozen=True, slots=True)
class DeliveryClaim:
    organization_id: UUID
    event_id: UUID
    consumer: str
    claimant_id: UUID
    generation: int
    attempt_count: int
    lease_expires_at: datetime

    @classmethod
    def from_projection(cls, claim: dict) -> "DeliveryClaim":
        return cls(
            organization_id=UUID(claim["organization_id"]),
            event_id=UUID(claim["event_id"]),
            consumer=claim["consumer"],
            claimant_id=UUID(claim["claimant_id"]),
            generation=claim["generation"],
            attempt_count=claim["attempt_count"],
            lease_expires_at=datetime.fromisoformat(claim["lease_expires_at"]),
        )

    def selectors(self) -> dict:
        return {
            "tenant": self.organization_id,
            "event": self.event_id,
            "consumer": self.consumer,
            "claimant": self.claimant_id,
            "generation": self.generation,
        }


def enumerate_notification_tenants(
    engine: Engine, after: UUID | None, limit: int
) -> list[UUID]:
    """Discover active tenants with due work; scoped claims remain authoritative."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid notification tenant limit")
    with engine.begin() as connection:
        return list(
            connection.scalars(
                text(
                    "SELECT organization_id FROM public.f01_b23_notification_tenants(:after,:limit)"
                ),
                {"after": after, "limit": limit},
            )
        )


def claim_delivery(
    engine: Engine,
    organization_id: UUID,
    policy: NotificationPolicy,
    event_id: UUID | None = None,
) -> DeliveryClaim | None:
    with engine.begin() as connection:
        claim = connection.scalar(
            text("""SELECT public.f01_b23_claim(:tenant,:event,:consumer,
                :claimant,:lease,:attempts)"""),
            {
                "tenant": organization_id,
                "event": event_id,
                "consumer": _CONSUMER,
                "claimant": uuid4(),
                "lease": policy.lease_seconds,
                "attempts": policy.max_attempts,
            },
        )
    return DeliveryClaim.from_projection(claim) if claim is not None else None


def publish_delivery(engine: Engine, claim: DeliveryClaim) -> dict:
    with engine.begin() as connection:
        return connection.scalar(
            text("""SELECT public.f01_b23_publish(
                :tenant,:event,:consumer,:claimant,:generation)"""),
            claim.selectors(),
        )


def reconcile_delivery(engine: Engine, claim: DeliveryClaim) -> dict:
    with engine.begin() as connection:
        return connection.scalar(
            text("""SELECT public.f01_b23_reconcile(
                :tenant,:event,:consumer,:claimant,:generation)"""),
            claim.selectors(),
        )


def fail_delivery(
    engine: Engine,
    claim: DeliveryClaim,
    policy: NotificationPolicy,
    category: FailureCategory,
) -> dict:
    with engine.begin() as connection:
        outcome = connection.scalar(
            text("""SELECT public.f01_b23_fail(:tenant,:event,:consumer,:claimant,
                :generation,:category,:attempts,:retry)"""),
            {
                **claim.selectors(),
                "category": category,
                "attempts": policy.max_attempts,
                "retry": policy.retry_seconds,
            },
        )
    if outcome["outcome"] == "FAILED":
        _LOG.warning(
            "Notification delivery failed: category=%s attempt=%s",
            outcome["failure_category"],
            outcome["attempt_reference"],
        )
    return outcome


def _reconcile_or_unknown(engine: Engine, claim: DeliveryClaim) -> dict:
    try:
        return reconcile_delivery(engine, claim)
    except DBAPIError:
        _LOG.warning("Notification delivery unresolved: attempt=%s", claim.claimant_id)
        return {
            "organization_id": str(claim.organization_id),
            "event_id": str(claim.event_id),
            "consumer": claim.consumer,
            "generation": claim.generation,
            "attempt_reference": str(claim.claimant_id),
            "outcome": "UNKNOWN",
        }


def _failed_publication(
    engine: Engine, claim: DeliveryClaim, policy: NotificationPolicy, error: DBAPIError
) -> dict:
    saved = _reconcile_or_unknown(engine, claim)
    if saved["outcome"] != "CLAIMED":
        return saved
    sqlstate = getattr(error.orig, "sqlstate", None)
    if sqlstate == "42501":
        # A revoked or expired generation must not finish or schedule a retry.
        return saved
    category: FailureCategory = (
        "INVALID_SOURCE"
        if sqlstate in ("23514", "P0002", "P0003", "22P02")
        else "PUBLICATION_FAILED"
    )
    try:
        return fail_delivery(engine, claim, policy, category)
    except DBAPIError:
        return _reconcile_or_unknown(engine, claim)


def dispatch_one(
    engine: Engine,
    organization_id: UUID,
    policy: NotificationPolicy,
    event_id: UUID | None = None,
) -> dict | None:
    """Commit claim first; reconcile any uncertain publication before mutation."""
    claim = claim_delivery(engine, organization_id, policy, event_id)
    if claim is None:
        return None
    try:
        return publish_delivery(engine, claim)
    except DBAPIError as error:
        return _failed_publication(engine, claim, policy, error)
