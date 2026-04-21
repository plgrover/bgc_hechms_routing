from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    yaml = None


@dataclass(slots=True)
class AppConfig:
    path: Path
    data: dict[str, Any]

    def resolve_path(self, value: str | Path) -> Path:
        candidate = Path(value)
        if candidate.is_absolute():
            return candidate
        return (self.path.parent.parent / candidate).resolve()

    @property
    def app_name(self) -> str:
        return str(self.data.get("app_name", "bgc-hechms-routing"))

    @property
    def simulation_mode(self) -> bool:
        return bool(self.data.get("simulation_mode", True))

    @property
    def artifacts_dir(self) -> Path:
        return self.resolve_path(self.data.get("artifacts_dir", "artifacts"))

    @property
    def retention_days(self) -> int:
        return int(self.data.get("retention_days", 7))

    @property
    def timezone_name(self) -> str:
        return str(self.data.get("timezone", "America/Denver"))

    @property
    def units(self) -> str:
        return str(self.data.get("units", "metric"))

    @property
    def forecast_horizon_hours(self) -> int:
        return int(self.data.get("forecast_horizon_hours", self.data.get("expected_horizon_hours", 48)))

    @property
    def operational_window_hours(self) -> int:
        return int(self.data.get("operational_window_hours", self.forecast_horizon_hours))

    @property
    def expected_horizon_hours(self) -> int:
        return self.forecast_horizon_hours

    @property
    def max_data_age_hours(self) -> int:
        return int(self.data.get("max_data_age_hours", 6))

    @property
    def expected_gauges(self) -> list[str]:
        configured = self.data.get("expected_gauges") or list(self.gauge_mappings.keys())
        return [str(item) for item in configured]

    @property
    def gauge_mappings(self) -> dict[str, dict[str, Any]]:
        raw = self.data.get("gauge_mappings", {})
        return {str(key): value for key, value in raw.items()}

    @property
    def hec_hms(self) -> dict[str, Any]:
        return dict(self.data.get("hec_hms", {}))


def load_config(config_path: str | Path) -> AppConfig:
    path = Path(config_path).resolve()
    text = path.read_text(encoding="utf-8-sig")

    parsed: dict[str, Any] | None = None
    if yaml is not None:
        parsed = yaml.safe_load(text)
    else:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "Config file is not valid JSON and PyYAML is not installed. "
                "Install requirements.txt or keep the config in JSON-compatible YAML."
            ) from exc

    if not isinstance(parsed, dict):
        raise ValueError(f"Config must deserialize to an object: {path}")

    return AppConfig(path=path, data=parsed)
