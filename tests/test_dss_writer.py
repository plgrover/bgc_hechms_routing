from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.services.dss_writer import build_dss_payload, prepare_run_project, resolve_dss_file


class DssWriterTests(unittest.TestCase):
    def test_build_dss_payload_groups_rows_by_pathname(self) -> None:
        rows = [
            {
                "source_gauge_id": "TAU001",
                "source_element": "Tau001-Source",
                "timestamp": "2016-06-01T00:00:00+00:00",
                "discharge": 10.0,
                "dss_pathname": "//TAU001/FLOW//1HOUR/GAGE/",
                "dss_units": "M3/S",
                "data_type": "INST-VAL",
            },
            {
                "source_gauge_id": "TAU001",
                "source_element": "Tau001-Source",
                "timestamp": "2016-06-01T01:00:00+00:00",
                "discharge": 11.0,
                "dss_pathname": "//TAU001/FLOW//1HOUR/GAGE/",
                "dss_units": "M3/S",
                "data_type": "INST-VAL",
            },
        ]

        payload = build_dss_payload(rows, Path("example.dss"))
        self.assertEqual(payload["dss_file"], "example.dss")
        self.assertEqual(len(payload["series"]), 1)
        self.assertEqual(payload["series"][0]["pathname"], "//TAU001/FLOW//1HOUR/GAGE/")
        self.assertEqual(payload["series"][0]["values"], [10.0, 11.0])

    def test_resolve_dss_file_reads_project_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_dir = Path(tmp)
            project_file = project_dir / "demo.hms"
            project_file.write_text("Project: Demo\n     DSS File Name: demo_input.dss\nEnd:\n", encoding="utf-8")

            class DummyConfig:
                hec_hms = {}

            resolved = resolve_dss_file(DummyConfig(), project_dir, project_file)
            self.assertEqual(resolved, (project_dir / "demo_input.dss").resolve())

    def test_prepare_run_project_rewrites_dss_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project_dir = root / "model"
            project_dir.mkdir()
            project_file = project_dir / "demo.hms"
            gage_file = project_dir / "demo.gage"
            project_file.write_text("Project: Demo\n     DSS File Name: demo_input.dss\nEnd:\n", encoding="utf-8")
            gage_file.write_text("Gage: X\n       DSS File Name: demo_input.dss\nEnd:\n", encoding="utf-8")

            working = prepare_run_project(root / "run", project_dir, project_file)
            working_project_file = Path(working["project_file"])
            working_gage_file = Path(working["project_path"]) / "demo.gage"

            self.assertIn("runtime_input.dss", working_project_file.read_text(encoding="utf-8"))
            self.assertIn("runtime_input.dss", working_gage_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
