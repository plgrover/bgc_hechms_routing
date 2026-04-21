from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import ForecastRecord, ValidationReport
from app.services.ingest import load_timezone


def validate_series_map(
    series_map: dict[str, list[ForecastRecord]],
    expected_gauges: list[str],
    horizon_hours: int,
    timezone_name: str,
    max_data_age_hours: int,
    trigger_time: datetime | None = None,
    forecast_horizon_hours: int | None = None,
) -> ValidationReport:
    report = ValidationReport()

    if not series_map:
        report.add("error", "empty_input", "No forecast series were found in the input CSV.")
        return report

    if forecast_horizon_hours is None:
        forecast_horizon_hours = horizon_hours

    missing_gauges = sorted(set(expected_gauges) - set(series_map.keys()))
    if missing_gauges:
        report.add(
            "error",
            "missing_gauges",
            f"Missing required gauges: {', '.join(missing_gauges)}",
        )

    extra_gauges = sorted(set(series_map.keys()) - set(expected_gauges))
    if extra_gauges:
        report.add(
            "warning",
            "ignored_gauges",
            (
                "These gauges are not configured as routing inflows and will be ignored during HMS input "
                f"mapping: {', '.join(extra_gauges)}"
            ),
        )

    local_tz = load_timezone(timezone_name)
    if trigger_time is None:
        trigger_time = datetime.now(timezone.utc).astimezone(local_tz)
    elif trigger_time.tzinfo is None:
        trigger_time = trigger_time.replace(tzinfo=local_tz)
    else:
        trigger_time = trigger_time.astimezone(local_tz)

    required_latest = trigger_time + timedelta(hours=max(forecast_horizon_hours - 1 - max_data_age_hours, 0))

    for gauge_id, records in sorted(series_map.items()):
        if len(records) < horizon_hours:
            report.add(
                "error",
                "insufficient_points",
                f"Gauge {gauge_id} has {len(records)} points; expected at least {horizon_hours}.",
            )

        timestamps = [record.timestamp for record in records]
        if len(timestamps) != len(set(timestamps)):
            report.add(
                "error",
                "duplicate_timestamps",
                f"Gauge {gauge_id} contains duplicate timestamps.",
            )

        for previous, current in zip(timestamps, timestamps[1:]):
            if current - previous != timedelta(hours=1):
                report.add(
                    "error",
                    "missing_timesteps",
                    (
                        f"Gauge {gauge_id} is not continuous hourly between "
                        f"{previous.isoformat()} and {current.isoformat()}."
                    ),
                )
                break

        if timestamps:
            latest = max(timestamps)
            if latest < required_latest:
                report.add(
                    "error",
                    "stale_forecast",
                    (
                        f"Gauge {gauge_id} ends at {latest.isoformat()}, which is earlier than the "
                        f"required freshness threshold {required_latest.isoformat()}."
                    ),
                )

        negatives = [record for record in records if record.discharge < 0]
        if negatives:
            report.add(
                "error",
                "negative_flow",
                f"Gauge {gauge_id} contains negative discharge values.",
            )

        extreme_values = [record.discharge for record in records if record.discharge > 1_000_000]
        if extreme_values:
            report.add(
                "warning",
                "extreme_spike",
                f"Gauge {gauge_id} contains {len(extreme_values)} unusually large discharge values.",
            )

    return report
