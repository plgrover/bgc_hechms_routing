from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.services.ingest import load_forecast_csv
from app.services.validation import validate_series_map


class ValidationTests(unittest.TestCase):
    def _write_csv(self, directory: str, rows: list[dict[str, object]]) -> Path:
        path = Path(directory) / "forecast.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["gauge_id", "timestamp", "discharge"])
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_complete_hourly_series_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            start = datetime(2026, 4, 6, 0, 0, tzinfo=timezone.utc)
            rows = []
            for gauge_id in ["G1", "G2"]:
                for offset in range(4):
                    rows.append(
                        {
                            "gauge_id": gauge_id,
                            "timestamp": (start + timedelta(hours=offset)).isoformat(),
                            "discharge": 100 + offset,
                        }
                    )

            csv_path = self._write_csv(tmp, rows)
            series_map = load_forecast_csv(csv_path, "America/Denver")
            report = validate_series_map(
                series_map,
                expected_gauges=["G1", "G2"],
                horizon_hours=4,
                forecast_horizon_hours=4,
                timezone_name="America/Denver",
                max_data_age_hours=6,
                trigger_time=start,
            )
            self.assertTrue(report.is_valid)

    def test_missing_timestep_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            start = datetime(2026, 4, 6, 0, 0, tzinfo=timezone.utc)
            rows = [
                {"gauge_id": "G1", "timestamp": start.isoformat(), "discharge": 100},
                {"gauge_id": "G1", "timestamp": (start + timedelta(hours=2)).isoformat(), "discharge": 120},
                {"gauge_id": "G2", "timestamp": start.isoformat(), "discharge": 80},
                {"gauge_id": "G2", "timestamp": (start + timedelta(hours=1)).isoformat(), "discharge": 82},
                {"gauge_id": "G2", "timestamp": (start + timedelta(hours=2)).isoformat(), "discharge": 83},
                {"gauge_id": "G2", "timestamp": (start + timedelta(hours=3)).isoformat(), "discharge": 84},
            ]

            csv_path = self._write_csv(tmp, rows)
            series_map = load_forecast_csv(csv_path, "America/Denver")
            report = validate_series_map(
                series_map,
                expected_gauges=["G1", "G2"],
                horizon_hours=4,
                forecast_horizon_hours=4,
                timezone_name="America/Denver",
                max_data_age_hours=6,
                trigger_time=start,
            )
            self.assertFalse(report.is_valid)
            self.assertIn("missing_timesteps", [item.code for item in report.errors])

    def test_extra_observed_gauge_is_ignored_with_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            start = datetime(2026, 4, 6, 0, 0, tzinfo=timezone.utc)
            rows = []
            for gauge_id in ["G1", "G2", "OBS_OUTLET"]:
                for offset in range(6):
                    rows.append(
                        {
                            "gauge_id": gauge_id,
                            "timestamp": (start + timedelta(hours=offset)).isoformat(),
                            "discharge": 50 + offset,
                        }
                    )

            csv_path = self._write_csv(tmp, rows)
            series_map = load_forecast_csv(csv_path, "America/Denver")
            report = validate_series_map(
                series_map,
                expected_gauges=["G1", "G2"],
                horizon_hours=6,
                forecast_horizon_hours=4,
                timezone_name="America/Denver",
                max_data_age_hours=6,
                trigger_time=start,
            )
            self.assertTrue(report.is_valid)
            self.assertIn("ignored_gauges", [item.code for item in report.warnings])


if __name__ == "__main__":
    unittest.main()
