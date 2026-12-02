"""Versioned reporting definitions; completed value is service value, not cash."""

from dataclasses import asdict, dataclass

DICTIONARY_VERSION = 1
ALL_STATUSES = (
    "Booked",
    "Waiting",
    "In Examination",
    "Completed",
    "Cancelled",
    "No-show",
)


@dataclass(frozen=True)
class MetricDefinition:
    id: str
    unit: str
    source_entity: str
    included_statuses: tuple[str, ...]
    date_basis: str
    replacement_treatment: str
    numerator: str
    denominator: None = None
    empty_population: str = "zero"
    optional: bool = False


def _current_count(metric_id: str, statuses: tuple[str, ...]) -> MetricDefinition:
    treatment = (
        "Count each current service-date ID once, including retained cancelled originals "
        "when its status qualifies; exclude moved-away IDs."
    )
    if metric_id == "TODAY_BOOKINGS_TOTAL":
        treatment += " Gross bookings, not outstanding workload."
    elif metric_id == "TODAY_IN_EXAMINATION":
        treatment += " Selected-date count, not the Doctor's shared all-date capacity."
    elif metric_id == "TODAY_WAITING":
        treatment += " Old Waiting remains on its original service date."
    return MetricDefinition(
        metric_id,
        "appointments",
        "Appointment",
        statuses,
        "CAIRO_SERVICE_DATE",
        treatment,
        "Distinct qualifying Appointment IDs",
    )


DEFINITIONS = (
    _current_count("TODAY_BOOKINGS_TOTAL", ALL_STATUSES),
    _current_count("TODAY_BOOKED_CURRENT", ("Booked",)),
    _current_count("TODAY_WAITING", ("Waiting",)),
    _current_count("TODAY_IN_EXAMINATION", ("In Examination",)),
    _current_count("TODAY_COMPLETED", ("Completed",)),
    _current_count("TODAY_CANCELLED_SERVICE", ("Cancelled",)),
    _current_count("TODAY_NO_SHOW", ("No-show",)),
    MetricDefinition(
        "GROSS_SCHEDULED_APPOINTMENTS",
        "appointments",
        "AppointmentNumberAssignment",
        ALL_STATUSES,
        "CAIRO_HISTORICAL_SERVICE_DATE",
        "Count distinct IDs ever assigned to the date, including moved-away IDs.",
        "Distinct historically assigned Appointment IDs",
    ),
    MetricDefinition(
        "CANCELLATION_EVENTS",
        "cancellation_actions",
        "SensitiveAudit",
        ("Cancelled",),
        "CAIRO_EVENT_DATE",
        "Count each audited cancellation action once on its event date; exclude outbox copies.",
        "Distinct cancellation action IDs",
    ),
    MetricDefinition(
        "COMPLETED_EXAMINATION_VALUE_EGP",
        "EGP",
        "AppointmentPriceSnapshot",
        ("Completed",),
        "CAIRO_SERVICE_DATE",
        "Sum frozen net once per qualifying Completed New Examination or preferential "
        "Follow-up; cancelled originals and retained cancelled Visits contribute no value.",
        "Sum of frozen net EGP; completed service value, not collected cash",
        empty_population="0.00",
    ),
    MetricDefinition(
        "PATIENT_FLOW",
        "admissions",
        "Visit",
        (),
        "CAIRO_ADMISSION_EVENT_DATE",
        "Count each distinct admission even if later cancelled, including repeated "
        "admissions of the same Patient.",
        "Distinct admitted Visit IDs",
    ),
    MetricDefinition(
        "UNIQUE_PATIENTS_SERVED",
        "patients",
        "Appointment",
        ("Completed",),
        "CAIRO_SERVICE_DATE",
        "Count each Patient once among qualifying completed services in the bucket.",
        "Distinct served Patient IDs",
        optional=True,
    ),
    MetricDefinition(
        "WEEKLY_MONTHLY_TRENDS",
        "base_metric_unit",
        "SelectedBaseMetric",
        (),
        "BASE_METRIC_BASIS",
        "Inherit the selected measure's rules; Cairo weeks start Saturday and months "
        "start on the first local day.",
        "Selected base metric per calendar bucket",
        empty_population="base_metric_empty_population",
    ),
)

BASE_METRIC_IDS = frozenset(definition.id for definition in DEFINITIONS[:-1])


def dictionary() -> dict:
    return {
        "dictionary_version": DICTIONARY_VERSION,
        "definitions": [asdict(definition) for definition in DEFINITIONS],
    }
