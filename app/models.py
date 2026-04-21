from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class ForecastRecord:
    gauge_id: str
    timestamp: datetime
    discharge: float


@dataclass(slots=True)
class ValidationIssue:
    level: str
    code: str
    message: str


@dataclass(slots=True)
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    def add(self, level: str, code: str, message: str) -> None:
        self.issues.append(ValidationIssue(level=level, code=code, message=message))

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level.lower() == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level.lower() == "warning"]

    @property
    def is_valid(self) -> bool:
        return not self.errors

    def require_valid(self) -> None:
        if self.errors:
            summary = "; ".join(f"{item.code}: {item.message}" for item in self.errors)
            raise ValueError(summary)

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "issues": [asdict(issue) for issue in self.issues],
        }


@dataclass(slots=True)
class RunResult:
    run_id: str
    status: str
    started_at: str
    finished_at: str | None = None
    message: str = ""
    run_dir: str = ""
    input_csv: str = ""
    output_csv: str = ""
    observed_csv: str = ""
    summary_json: str = ""
    logs: list[str] = field(default_factory=list)
    validation: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
