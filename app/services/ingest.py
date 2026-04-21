from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from app.models import ForecastRecord

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore


def load_timezone(timezone_name: str):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(timezone_name)
        except Exception:
            pass
    return timezone(timedelta(hours=-7), name="MST")


def parse_timestamp(value: str, timezone_name: str) -> datetime:
    cleaned = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(cleaned)
    target_tz = load_timezone(timezone_name)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=target_tz)
    return parsed.astimezone(target_tz)


def load_series_csv(
    csv_path: str | Path,
    timezone_name: str,
    gauge_field: str = "gauge_id",
    value_field: str = "discharge",
) -> dict[str, list[ForecastRecord]]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {gauge_field, "timestamp", value_field}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError(
                f"CSV must contain columns {sorted(required)}; got {reader.fieldnames or []}"
            )

        grouped: dict[str, list[ForecastRecord]] = defaultdict(list)
        for line_number, row in enumerate(reader, start=2):
            gauge_id = (row.get(gauge_field) or "").strip()
            if not gauge_id:
                raise ValueError(f"Blank gauge ID at line {line_number}")

            timestamp_value = row.get("timestamp") or ""
            parsed_time = parse_timestamp(timestamp_value, timezone_name)

            try:
                discharge = float(row.get(value_field, ""))
            except ValueError as exc:
                raise ValueError(f"Invalid discharge value at line {line_number}") from exc

            grouped[gauge_id].append(
                ForecastRecord(gauge_id=gauge_id, timestamp=parsed_time, discharge=discharge)
            )

    for gauge_id, records in grouped.items():
        grouped[gauge_id] = sorted(records, key=lambda item: item.timestamp)

    return dict(grouped)


def load_forecast_csv(csv_path: str | Path, timezone_name: str) -> dict[str, list[ForecastRecord]]:
    return load_series_csv(csv_path=csv_path, timezone_name=timezone_name)


def flatten_records(series_map: dict[str, Iterable[ForecastRecord]]) -> list[ForecastRecord]:
    rows: list[ForecastRecord] = []
    for _, records in series_map.items():
        rows.extend(list(records))
    return sorted(rows, key=lambda item: (item.gauge_id, item.timestamp))
