from __future__ import annotations

import unittest
from datetime import datetime, timezone

from app.models import ForecastRecord
from app.services.metrics import compute_aligned_metrics


class MetricsTests(unittest.TestCase):
    def test_compute_aligned_metrics(self) -> None:
        timestamp = datetime(2026, 4, 6, 0, 0, tzinfo=timezone.utc)
        observed = {
            "G1": [
                ForecastRecord("G1", timestamp, 10.0),
                ForecastRecord("G1", timestamp.replace(hour=1), 12.0),
            ]
        }
        simulated = {
            "G1": [
                ForecastRecord("G1", timestamp, 9.5),
                ForecastRecord("G1", timestamp.replace(hour=1), 12.5),
            ]
        }

        metrics = compute_aligned_metrics(observed, simulated)
        self.assertAlmostEqual(metrics["rmse"], 0.5, places=4)
        self.assertAlmostEqual(metrics["nse"], 0.75, places=4)


if __name__ == "__main__":
    unittest.main()
