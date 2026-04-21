from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.config import load_config


class ConfigTests(unittest.TestCase):
    def test_load_config_handles_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"app_name": "demo", "simulation_mode": true}', encoding="utf-8-sig")
            config = load_config(path)
            self.assertEqual(config.app_name, "demo")
            self.assertTrue(config.simulation_mode)


if __name__ == "__main__":
    unittest.main()
