"""Transaction-scoped device commands and fenced actual-worker persistence."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from carepulse.notifications.webpush import (
    PushAuthorization,
    PushClaim,
    PushDeliveryPolicy,
    PushSubscription,
    PushTarget,
    TransportOutcome,
)


def subscribe(
    connection: Connection, subscription: PushSubscription | None = None
) -> dict:
    return connection.scalar(
        text("SELECT public.f01_b24_subscribe(:endpoint,:p256dh,:auth)"),
        {
            "endpoint": subscription.endpoint if subscription else None,
            "p256dh": subscription.p256dh if subscription else None,
            "auth": subscription.auth if subscription else None,
        },
    )


def unsubscribe(connection: Connection) -> dict:
    return connection.scalar(text("SELECT public.f01_b24_unsubscribe()"))


def _target(target: PushTarget) -> dict:
    return {
        "tenant": target.organization_id,
        "event": target.event_id,
        "device": target.device_subscription_id,
    }


def _claim(claim: PushClaim) -> dict:
    return {
        **_target(claim.target),
        "claimant": claim.claimant_id,
        "generation": claim.generation,
    }


def _policy(policy: PushDeliveryPolicy) -> dict:
    return {
        "lease": policy.attempts.lease_seconds,
        "attempts": policy.attempts.max_attempts,
        "retry": policy.attempts.retry_seconds,
        "idle": policy.session_idle_minutes,
    }


def _subscription(projection: dict) -> PushSubscription:
    return PushSubscription(
        projection["endpoint"], projection["p256dh"], projection["auth"]
    )


class PostgresPushAttemptStore:
    """Only committed capability results can be handed to the transport."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def _call(self, statement: str, parameters: dict):
        with self._engine.begin() as connection:
            return connection.scalar(text(statement), parameters)

    def claim(self, target: PushTarget, policy: PushDeliveryPolicy) -> PushClaim | None:
        projection = self._call(
            """SELECT public.f01_b24_claim(:tenant,:event,:device,:claimant,
                :lease,:attempts,:idle)""",
            {**_target(target), **_policy(policy), "claimant": uuid4()},
        )
        if projection is None:
            return None
        return PushClaim(
            target,
            UUID(projection["claimant_id"]),
            projection["generation"],
            projection["attempt_count"],
            datetime.fromisoformat(projection["lease_expires_at"]),
        )

    def prepare(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushSubscription | None:
        projection = self._call(
            """SELECT public.f01_b24_prepare(:tenant,:event,:device,:claimant,
                :generation,:attempts,:idle)""",
            {**_claim(claim), **_policy(policy)},
        )
        return _subscription(projection) if projection is not None else None

    def _authorize(
        self, claim: PushClaim, policy: PushDeliveryPolicy, phase: str
    ) -> PushAuthorization | None:
        projection = self._call(
            """SELECT public.f01_b24_authorize(:tenant,:event,:device,:claimant,
                :generation,:attempts,:idle,:phase)""",
            {**_claim(claim), **_policy(policy), "phase": phase},
        )
        if projection is None:
            return None
        return PushAuthorization(
            _subscription(projection),
            "DOCTOR_ATTENDANCE",
            "DOCTOR_OWNER",
            projection["name_consent"],
            projection["patient_name"],
        )

    def authorize(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushAuthorization | None:
        return self._authorize(claim, policy, "AUTHORIZE")

    def reauthorize(
        self, claim: PushClaim, policy: PushDeliveryPolicy
    ) -> PushAuthorization | None:
        return self._authorize(claim, policy, "HANDOFF")

    def finish(
        self, claim: PushClaim, outcome: TransportOutcome, policy: PushDeliveryPolicy
    ) -> str:
        return self._call(
            """SELECT public.f01_b24_finish(:tenant,:event,:device,:claimant,
                :generation,:outcome,:attempts,:retry)""",
            {**_claim(claim), **_policy(policy), "outcome": outcome},
        )

    def reconcile(self, claim: PushClaim) -> str:
        try:
            return self._call(
                """SELECT public.f01_b24_reconcile(:tenant,:event,:device,
                    :claimant,:generation)""",
                _claim(claim),
            )
        except DBAPIError:
            return "UNKNOWN"
