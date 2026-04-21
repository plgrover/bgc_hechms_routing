from __future__ import annotations

import argparse
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from app.config import load_config
from app.models import RunResult
from app.services.export import archive_file, cleanup_old_runs, create_run_dir, write_json
from app.services.hms_runner import run_hms
from app.services.ingest import load_forecast_csv, load_series_csv
from app.services.mapping import prepare_mapped_rows
from app.services.metrics import compute_aligned_metrics
from app.services.validation import validate_series_map
from app.ui.dashboard import serve_dashboard


def _parse_trigger_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def execute_run(
    csv_path: str | Path,
    config_path: str | Path,
    observed_csv: str | Path | None = None,
    trigger_time: datetime | None = None,
) -> RunResult:
    config = load_config(config_path)
    started_at = datetime.now(timezone.utc)
    run_id = started_at.astimezone().strftime("%Y%m%d_%H%M%S")
    run_dir = create_run_dir(config.artifacts_dir, run_id)

    archived_input = archive_file(csv_path, run_dir / Path(csv_path).name)
    archive_file(config.path, run_dir / config.path.name)

    result = RunResult(
        run_id=run_id,
        status="running",
        started_at=started_at.isoformat(),
        run_dir=str(run_dir),
        input_csv=str(archived_input),
    )

    try:
        forecast_map = load_forecast_csv(csv_path, config.timezone_name)
        validation = validate_series_map(
            forecast_map,
            expected_gauges=config.expected_gauges,
            horizon_hours=config.operational_window_hours,
            forecast_horizon_hours=config.forecast_horizon_hours,
            timezone_name=config.timezone_name,
            max_data_age_hours=config.max_data_age_hours,
            trigger_time=trigger_time,
        )
        result.validation = validation.to_dict()
        write_json(run_dir / "validation_report.json", result.validation)
        validation.require_valid()

        mapped_rows = prepare_mapped_rows(
            forecast_map,
            gauge_mappings=config.gauge_mappings,
            units=config.units,
        )
        hms_result = run_hms(mapped_rows, run_dir, config)

        result.status = str(hms_result.get("status", "completed"))
        result.output_csv = str(hms_result.get("output_csv", ""))
        result.message = str(hms_result.get("message", "Run completed."))
        log_path = str(hms_result.get("log_path", ""))
        if log_path:
            result.logs.append(log_path)
        dss_write_log = str(hms_result.get("dss_write_log", ""))
        if dss_write_log:
            result.logs.append(dss_write_log)
        dss_read_log = str(hms_result.get("dss_read_log", ""))
        if dss_read_log:
            result.logs.append(dss_read_log)
        result.extra.update(
            {
                "input_dss_file": str(hms_result.get("dss_file", "")),
                "working_project_path": str(hms_result.get("working_project_path", "")),
                "working_project_file": str(hms_result.get("working_project_file", "")),
            }
        )

        if observed_csv:
            archived_observed = archive_file(observed_csv, run_dir / Path(observed_csv).name)
            result.observed_csv = str(archived_observed)
            observed_map = load_series_csv(observed_csv, config.timezone_name)
            routed_map = load_series_csv(
                result.output_csv,
                config.timezone_name,
                gauge_field="gauge_id",
                value_field="discharge",
            )
            result.metrics = compute_aligned_metrics(observed_map, routed_map)

    except Exception as exc:  # pragma: no cover - exercised by manual runs
        result.status = "failed"
        result.message = str(exc)
        error_log = run_dir / "error.log"
        error_log.write_text(traceback.format_exc(), encoding="utf-8")
        result.logs.append(str(error_log))

    result.finished_at = datetime.now(timezone.utc).isoformat()
    summary_path = write_json(run_dir / "run_summary.json", result.to_dict())
    result.summary_json = str(summary_path)
    cleanup_old_runs(config.artifacts_dir, config.retention_days)
    write_json(run_dir / "run_summary.json", result.to_dict())
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the BGC HEC-HMS routing workflow.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Execute a routing run from a forecast CSV.")
    run_parser.add_argument("--csv", required=True, help="Path to the forecast CSV.")
    run_parser.add_argument("--config", default="config/model_config.yaml", help="Path to the app config.")
    run_parser.add_argument("--trigger-time", help="Optional ISO timestamp for validation timing.")

    replay_parser = subparsers.add_parser("replay", help="Execute a run and compare against observed data.")
    replay_parser.add_argument("--csv", required=True, help="Path to the forecast CSV.")
    replay_parser.add_argument("--observed", required=True, help="Path to the observed/reference CSV.")
    replay_parser.add_argument("--config", default="config/model_config.yaml", help="Path to the app config.")
    replay_parser.add_argument("--trigger-time", help="Optional ISO timestamp for validation timing.")

    serve_parser = subparsers.add_parser("serve", help="Launch the local dashboard.")
    serve_parser.add_argument("--config", default="config/model_config.yaml", help="Path to the app config.")
    serve_parser.add_argument("--host", default="127.0.0.1", help="Dashboard host.")
    serve_parser.add_argument("--port", type=int, default=8000, help="Dashboard port.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "serve":
        config = load_config(args.config)
        serve_dashboard(config.artifacts_dir, host=args.host, port=args.port)
        return 0

    trigger_time = _parse_trigger_time(getattr(args, "trigger_time", None))
    observed_csv = getattr(args, "observed", None)
    result = execute_run(
        csv_path=args.csv,
        config_path=args.config,
        observed_csv=observed_csv,
        trigger_time=trigger_time,
    )

    print(f"Run ID: {result.run_id}")
    print(f"Status: {result.status}")
    print(f"Message: {result.message}")
    if result.output_csv:
        print(f"Output CSV: {result.output_csv}")
    print(f"Summary JSON: {result.summary_json}")

    return 0 if result.status in {"completed", "simulated"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
