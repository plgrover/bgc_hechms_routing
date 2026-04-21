from __future__ import annotations

from typing import Any

from app.models import ForecastRecord


def prepare_mapped_rows(
    series_map: dict[str, list[ForecastRecord]],
    gauge_mappings: dict[str, dict[str, Any]],
    units: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    for source_gauge, records in sorted(series_map.items()):
        mapping = gauge_mappings.get(source_gauge)
        if not mapping:
            continue

        target_gauge = str(mapping.get("hms_gauge_id", source_gauge))
        dss_pathname = str(mapping.get("dss_pathname", ""))
        source_element = str(mapping.get("source_element", ""))
        dss_units = str(mapping.get("dss_units", "M3/S"))
        data_type = str(mapping.get("data_type", "INST-VAL"))

        for record in records:
            rows.append(
                {
                    "source_gauge_id": source_gauge,
                    "target_gauge_id": target_gauge,
                    "source_element": source_element,
                    "timestamp": record.timestamp.isoformat(),
                    "discharge": round(record.discharge, 3),
                    "units": units,
                    "dss_pathname": dss_pathname,
                    "dss_units": dss_units,
                    "data_type": data_type,
                }
            )

    return rows
