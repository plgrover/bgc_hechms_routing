from __future__ import annotations

import csv
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


def create_run_dir(artifacts_dir: str | Path, run_id: str) -> Path:
    run_dir = Path(artifacts_dir) / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def archive_file(source: str | Path, destination: str | Path) -> Path:
    destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination_path)
    return destination_path


def write_csv(path: str | Path, rows: list[dict[str, Any]]) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = list(rows[0].keys()) if rows else []
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        if fieldnames:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    return output_path


def write_json(path: str | Path, payload: dict[str, Any]) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path


def cleanup_old_runs(artifacts_dir: str | Path, retention_days: int) -> None:
    runs_dir = Path(artifacts_dir) / "runs"
    if not runs_dir.exists():
        return

    cutoff = datetime.now() - timedelta(days=retention_days)
    for child in runs_dir.iterdir():
        if not child.is_dir():
            continue
        modified_at = datetime.fromtimestamp(child.stat().st_mtime)
        if modified_at < cutoff:
            shutil.rmtree(child, ignore_errors=True)


def load_run_summaries(artifacts_dir: str | Path) -> list[dict[str, Any]]:
    runs_dir = Path(artifacts_dir) / "runs"
    if not runs_dir.exists():
        return []

    summaries: list[dict[str, Any]] = []
    for summary_file in runs_dir.glob("*/run_summary.json"):
        try:
            summaries.append(json.loads(summary_file.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue

    return sorted(summaries, key=lambda item: item.get("started_at", ""), reverse=True)
