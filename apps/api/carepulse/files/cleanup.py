"""Worker cleanup uses the actual database claim and exact immutable locators."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from carepulse.config import FileRuntimeSettings
from carepulse.files.storage import PrivateStorage
from carepulse.identity.contracts import ContractError


@dataclass(frozen=True, slots=True)
class CleanupTarget:
    organization_id: UUID
    owner_kind: str
    owner_id: UUID
    generation: int
    claimant_id: UUID


def _claim_parameters(target: CleanupTarget) -> dict:
    return {
        "tenant": target.organization_id,
        "owner_kind": target.owner_kind,
        "owner": target.owner_id,
        "generation": target.generation,
        "claimant": target.claimant_id,
    }


def cleanup_generation(
    engine: Engine, settings: FileRuntimeSettings, target: CleanupTarget
) -> None:
    """Call again with the same claimant after uncertain acknowledgments."""
    if (
        not settings.disposal_enabled
        or settings.lease_seconds <= 0
        or target.owner_kind not in {"ATTACHMENT", "EXPORT"}
        or target.generation <= 0
    ):
        raise ContractError(503)
    parameters = _claim_parameters(target)
    try:
        with engine.begin() as connection:
            locators = (
                connection.execute(
                    text("""
                SELECT * FROM public.f01_b21_cleanup_claim(
                    :tenant, :owner_kind, :owner, :generation, :claimant,
                    clock_timestamp() + make_interval(secs => :lease_seconds),
                    clock_timestamp() - make_interval(secs => :lease_seconds)
                )
                """),
                    {**parameters, "lease_seconds": settings.lease_seconds},
                )
                .scalars()
                .all()
            )
    except DBAPIError:
        raise ContractError(503) from None
    storage = PrivateStorage(settings.root)
    for locator in locators:
        storage.delete(locator)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("""
                SELECT public.f01_b21_cleanup_finish(
                    :tenant, :owner_kind, :owner, :generation, :claimant
                )
                """),
                parameters,
            )
    except DBAPIError:
        raise ContractError(503) from None


def cleanup_preflight(
    engine: Engine,
    settings: FileRuntimeSettings,
    target: CleanupTarget,
    attempt_id: UUID,
) -> None:
    """Dispose only exact abandoned or consumed preflight metadata, never an original."""
    if (
        not settings.disposal_enabled
        or settings.lease_seconds <= 0
        or target.owner_kind not in {"ATTACHMENT", "EXPORT"}
        or target.generation <= 0
    ):
        raise ContractError(503)
    parameters = _claim_parameters(target)
    del parameters["owner_kind"]
    parameters["attempt"] = attempt_id
    prefix = "f01_b21" if target.owner_kind == "ATTACHMENT" else "f01_b22"
    try:
        with engine.begin() as connection:
            locators = (
                connection.execute(
                    text(f"""
                SELECT * FROM public.{prefix}_preflight_cleanup_claim(
                    :tenant, :owner, :generation, :attempt, :claimant,
                    clock_timestamp() + make_interval(secs => :lease_seconds)
                )
                """),
                    {**parameters, "lease_seconds": settings.lease_seconds},
                )
                .scalars()
                .all()
            )
    except DBAPIError:
        raise ContractError(503) from None
    storage = PrivateStorage(settings.root)
    for locator in locators:
        if locator != str(attempt_id):
            raise ContractError(503)
        storage.delete(locator)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(f"""
                SELECT public.{prefix}_preflight_cleanup_finish(
                    :tenant, :owner, :generation, :attempt, :claimant
                )
                """),
                parameters,
            )
    except DBAPIError:
        raise ContractError(503) from None
