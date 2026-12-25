from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol


class _StageLike(Protocol):
    department: object
    quantity_received: int
    quantity_completed: int


def percent(completed: int | float, total: int | float) -> float:
    """Return a percentage rounded to two decimal places, never dividing by zero."""
    if not total or total <= 0:
        return 0.0
    return round((float(completed) / float(total)) * 100, 2)


def integer_percent(completed: int | float, total: int | float) -> int:
    """Integer variant used by legacy integer progress columns."""
    if not total or total <= 0:
        return 0
    value = round((float(completed) / float(total)) * 100)
    return max(0, min(100, int(value)))


def aggregate_department_progress(
    stages: Iterable[_StageLike],
) -> list[dict[str, object]]:
    """Aggregate quantity progress per department from project stages.

    Aggregation sums raw quantities before calculating the percentage; it never
    averages department percentages.
    """
    grouped: dict[object, dict[str, int]] = {}
    for stage in stages:
        bucket = grouped.setdefault(
            stage.department,
            {"quantity_received": 0, "quantity_completed": 0, "stage_count": 0},
        )
        bucket["quantity_received"] += int(stage.quantity_received or 0)
        bucket["quantity_completed"] += int(stage.quantity_completed or 0)
        bucket["stage_count"] += 1
    results: list[dict[str, object]] = []
    for department, bucket in grouped.items():
        value = getattr(department, "value", department)
        results.append(
            {
                "department": value,
                "quantity_received": bucket["quantity_received"],
                "quantity_completed": bucket["quantity_completed"],
                "progress_percent": percent(
                    bucket["quantity_completed"], bucket["quantity_received"]
                ),
            }
        )
    results.sort(key=lambda row: str(row["department"]))
    return results
