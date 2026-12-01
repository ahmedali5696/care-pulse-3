"""Bounded, signed, tenant-scoped aggregate reads."""

import re
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Request

from carepulse.config import ConfigError, report_range_limit
from carepulse.identity.authorization import AuthorizedStaff, protected_transaction
from carepulse.identity.contracts import (
    ContractError,
    ResourceFields,
    project_visible_resource,
    success_response,
)
from carepulse.identity.signing import raw_body_sha256
from carepulse.reporting.metrics import (
    BASE_METRIC_IDS,
    DEFINITIONS,
    DICTIONARY_VERSION,
    dictionary,
)
from carepulse.reporting.queries import read_report

router = APIRouter(prefix="/v1")
_QUERY_KEYS = {
    "METRIC_DICTIONARY_READ": frozenset(),
    "DASHBOARD_READ": frozenset({"service_date"}),
    "REPORT_TRENDS_READ": frozenset({"start_date", "end_date", "metric", "bucket"}),
    "REPORT_THROUGHPUT_READ": frozenset({"start_at", "end_at", "bucket"}),
}
_MONEY_METRIC = "COMPLETED_EXAMINATION_VALUE_EGP"
_METRIC_BASES = {definition.id: definition.date_basis for definition in DEFINITIONS}


def _date(raw: str) -> date:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        raise ValueError("Invalid date")
    return date.fromisoformat(raw)


def _instant(raw: str) -> datetime:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", raw):
        raise ValueError("Invalid instant")
    return datetime.fromisoformat(raw)


def _validate_query(request: Request, purpose: str) -> dict[str, str]:
    identity = request.scope["carepulse.identity"]
    params = request.query_params
    if (
        len(params.multi_items()) != len(params)
        or set(params) != _QUERY_KEYS[purpose]
        or identity.idempotency_key
        or identity.body_sha256 != raw_body_sha256(b"")
    ):
        raise ContractError(422)
    try:
        if purpose == "DASHBOARD_READ":
            _date(params["service_date"])
        elif purpose == "REPORT_TRENDS_READ":
            if params["metric"] not in BASE_METRIC_IDS or params["bucket"] not in {
                "day",
                "week",
                "month",
            }:
                raise ValueError("Invalid metric or bucket")
            span = (_date(params["end_date"]) - _date(params["start_date"])).days
            if not 0 < span <= report_range_limit(purpose):
                raise ValueError("Invalid report range")
        elif purpose == "REPORT_THROUGHPUT_READ":
            if params["bucket"] != "day":
                raise ValueError("Invalid bucket")
            span = (
                _instant(params["end_at"]) - _instant(params["start_at"])
            ).total_seconds()
            if not 0 < span <= report_range_limit(purpose):
                raise ValueError("Invalid report range")
    except ConfigError:
        raise ContractError(503) from None
    except ValueError:
        raise ContractError(422) from None
    return dict(params)


def _metric_value(metric: str, value: object) -> str | int:
    if metric == _MONEY_METRIC:
        if isinstance(value, str) and re.fullmatch(r"[0-9]+\.[0-9]{2}", value):
            return value
    elif type(value) is int and value >= 0:
        return value
    raise ContractError(503)


def _project_buckets(report: dict, projection: dict) -> list[dict]:
    metric = projection["metric"]
    if metric not in BASE_METRIC_IDS or projection["basis"] != _METRIC_BASES[metric]:
        raise ContractError(503)
    buckets = report.get("buckets")
    if not isinstance(buckets, list):
        raise ContractError(503)
    try:
        return [
            {
                "date": _date(bucket["date"]).isoformat(),
                "value": _metric_value(metric, bucket["value"]),
            }
            for bucket in buckets
        ]
    except (KeyError, TypeError, ValueError):
        raise ContractError(503) from None


def _project(
    report: dict, actor: AuthorizedStaff, purpose: str, selectors: dict[str, str]
) -> dict:
    scalar_fields = {"as_of", "dictionary_version"} | _QUERY_KEYS[purpose]
    if purpose in {"REPORT_TRENDS_READ", "REPORT_THROUGHPUT_READ"}:
        scalar_fields |= {"basis", "metric"}
    fields = ResourceFields(
        readable={
            role: frozenset(scalar_fields) for role in ("DOCTOR_OWNER", "RECEPTIONIST")
        },
        writable={},
    )
    try:
        report["organization_id"] = UUID(report["organization_id"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ContractError(503) from None
    projection = project_visible_resource(
        report,
        actor.organization_id,
        actor.role,
        fields,
    )
    if (
        set(projection) != scalar_fields
        or projection["dictionary_version"] != DICTIONARY_VERSION
        or not isinstance(projection["as_of"], str)
        or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z",
            projection["as_of"],
        )
        or any(projection[key] != value for key, value in selectors.items())
    ):
        raise ContractError(503)
    if purpose == "METRIC_DICTIONARY_READ":
        projection.update(dictionary())
    elif purpose == "DASHBOARD_READ":
        metrics = report.get("metrics")
        if not isinstance(metrics, dict) or set(metrics) != BASE_METRIC_IDS:
            raise ContractError(503)
        projection["metrics"] = {
            metric: _metric_value(metric, value) for metric, value in metrics.items()
        }
    else:
        if (
            purpose == "REPORT_THROUGHPUT_READ"
            and projection["metric"] != "PATIENT_FLOW"
        ):
            raise ContractError(503)
        projection["buckets"] = _project_buckets(report, projection)
    return projection


def _read(request: Request, purpose: str):
    selectors = _validate_query(request, purpose)
    with protected_transaction(
        request.app.state.db_engine,
        request.scope["carepulse.identity"],
        request.app.state.service_config.policy.session_idle_minutes,
    ) as (connection, actor):
        return success_response(
            _project(read_report(connection), actor, purpose, selectors), 0
        )


@router.get("/metrics/dictionary")
def get_dictionary(request: Request):
    return _read(request, "METRIC_DICTIONARY_READ")


@router.get("/dashboard")
def get_dashboard(request: Request):
    return _read(request, "DASHBOARD_READ")


@router.get("/reports/trends")
def get_trends(request: Request):
    return _read(request, "REPORT_TRENDS_READ")


@router.get("/reports/throughput")
def get_throughput(request: Request):
    return _read(request, "REPORT_THROUGHPUT_READ")
