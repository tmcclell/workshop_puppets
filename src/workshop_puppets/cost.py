import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import read_json_lines
from workshop_puppets.validation import validate_document


def load_usage_ledger(root: Path, path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, record in enumerate(read_json_lines(path), start=1):
        validate_document(
            root,
            record,
            "usage-record.schema.json",
            source=f"{path}:{line_number}",
        )
        records.append(record)
    return records


def summarize_usage(
    records: list[dict[str, Any]],
    *,
    finished_minutes: float,
    remaining_minutes: float,
) -> dict[str, Any]:
    if finished_minutes < 0 or remaining_minutes < 0:
        raise WorkshopError(
            "Finished and remaining minutes cannot be negative.",
            code="invalid_cost_input",
        )
    if not math.isfinite(finished_minutes) or not math.isfinite(remaining_minutes):
        raise WorkshopError(
            "Finished and remaining minutes must be finite.",
            code="invalid_cost_input",
        )
    elapsed_by_category: defaultdict[str, float] = defaultdict(float)
    cash_by_category: defaultdict[str, float] = defaultdict(float)
    unknown_cash = 0
    unknown_recurring_cash = 0
    estimated_record_count = 0
    recurring_measured_count = 0
    estimated_cash_by_category: defaultdict[str, float] = defaultdict(float)
    outcomes: defaultdict[str, int] = defaultdict(int)
    currencies: set[str] = set()
    record_ids: set[str] = set()
    for record in records:
        if record["record_id"] in record_ids:
            raise WorkshopError(
                f"Duplicate usage record ID: {record['record_id']}",
                code="duplicate_usage_record",
            )
        record_ids.add(record["record_id"])
        if not math.isfinite(record["elapsed_seconds"]):
            raise WorkshopError(
                f"Usage elapsed time is not finite for {record['record_id']}.",
                code="invalid_cost_input",
            )
        if record["cash_cost"] is not None and not math.isfinite(record["cash_cost"]):
            raise WorkshopError(
                f"Usage cash cost is not finite for {record['record_id']}.",
                code="invalid_cost_input",
            )
        elapsed_by_category[record["category"]] += record["elapsed_seconds"]
        outcomes[record["outcome"]] += 1
        if record["estimated"]:
            estimated_record_count += 1
            if record["cash_cost"] is not None:
                estimated_cash_by_category[record["category"]] += record["cash_cost"]
                currencies.add(record["cash_currency"])
            continue
        if record["cash_cost"] is None:
            unknown_cash += 1
            if record["category"] == "recurring-production":
                unknown_recurring_cash += 1
        else:
            cash_by_category[record["category"]] += record["cash_cost"]
            currencies.add(record["cash_currency"])
        if record["category"] == "recurring-production":
            recurring_measured_count += 1
    if len(currencies) > 1:
        raise WorkshopError(
            "Usage records mix currencies and cannot be combined safely.",
            code="mixed_currency",
            details={"currencies": sorted(currencies)},
        )
    recurring_cash = cash_by_category["recurring-production"]
    cost_per_minute = (
        recurring_cash / finished_minutes
        if (
            finished_minutes > 0
            and recurring_measured_count > 0
            and unknown_recurring_cash == 0
        )
        else None
    )
    forecast: dict[str, float | None]
    if cost_per_minute is None:
        forecast = {"low": None, "expected": None, "high": None}
    else:
        forecast = {
            "low": round(cost_per_minute * remaining_minutes * 0.75, 4),
            "expected": round(cost_per_minute * remaining_minutes, 4),
            "high": round(cost_per_minute * remaining_minutes * 1.5, 4),
        }
    return {
        "record_count": len(records),
        "finished_minutes": finished_minutes,
        "remaining_minutes": remaining_minutes,
        "elapsed_seconds_by_category": dict(sorted(elapsed_by_category.items())),
        "cash_by_category": dict(sorted(cash_by_category.items())),
        "estimated_cash_by_category": dict(sorted(estimated_cash_by_category.items())),
        "currency": next(iter(currencies), None),
        "unknown_cash_records": unknown_cash,
        "estimated_records": estimated_record_count,
        "recurring_measured_records": recurring_measured_count,
        "outcomes": dict(sorted(outcomes.items())),
        "recurring_cash_per_finished_minute": cost_per_minute,
        "remaining_forecast": forecast,
        "forecast_status": (
            "pending-measured-production"
            if cost_per_minute is None
            else "calculated-from-measured-production"
        ),
    }
