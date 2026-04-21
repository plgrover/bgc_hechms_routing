from __future__ import annotations

import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.services.dss_writer import prepare_run_project, read_outlet_from_dss, write_mapped_rows_to_dss
from app.services.export import write_csv


def _simulate_routing(
    mapped_rows: list[dict[str, Any]],
    outlet_config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in mapped_rows:
        grouped[str(row["target_gauge_id"])].append(row)

    output_rows: list[dict[str, Any]] = []
    outlet_by_ts: dict[str, float] = defaultdict(float)

    for target_gauge, rows in grouped.items():
        routed_previous: float | None = None
        for row in sorted(rows, key=lambda item: item["timestamp"]):
            inflow = float(row["discharge"])
            routed = inflow if routed_previous is None else (0.65 * inflow) + (0.35 * routed_previous)
            routed_previous = routed
            output_rows.append(
                {
                    "gauge_id": target_gauge,
                    "timestamp": row["timestamp"],
                    "discharge": round(routed, 3),
                    "source_gauge_id": row["source_gauge_id"],
                    "mode": "simulation",
                }
            )
            if outlet_config:
                outlet_by_ts[str(row["timestamp"])] += routed

    if outlet_config:
        outlet_gauge_id = str(outlet_config.get("gauge_id", "outlet"))
        outlet_element = str(outlet_config.get("element_name", "Outlet"))
        for ts, total_flow in sorted(outlet_by_ts.items()):
            output_rows.append(
                {
                    "gauge_id": outlet_gauge_id,
                    "timestamp": ts,
                    "discharge": round(total_flow, 3),
                    "source_gauge_id": outlet_element,
                    "mode": "simulation",
                }
            )

    return output_rows


def _build_hms_run_script(project_path: Path, project_file: Path, run_name: str) -> str:
    project_dir = project_path.as_posix()
    project_name = project_file.stem
    escaped_run_name = run_name.replace("\\", "\\\\").replace('"', '\\"')
    return (
        "from hms.model.JythonHms import *\n"
        f'OpenProject("{project_name}", r"{project_dir}")\n'
        f'ComputeRun("{escaped_run_name}")\n'
        "Exit(0)\n"
    )


def run_hms(mapped_rows: list[dict[str, Any]], run_dir: str | Path, config) -> dict[str, Any]:
    run_path = Path(run_dir)
    input_csv = run_path / "transformed_input.csv"
    write_csv(input_csv, mapped_rows)

    hms_config = config.hec_hms
    executable = str(hms_config.get("executable", "")).strip()
    command_template = str(hms_config.get("command_template", "")).strip()
    project_path = config.resolve_path(hms_config.get("project_path", "model/project"))
    basin_name = str(hms_config.get("basin_name", "RoutingBasin"))
    run_name = str(hms_config.get("run_name", basin_name)).strip()

    hms_root = Path(executable).resolve().parent if executable else Path()
    launcher_path = Path(executable).resolve() if executable else Path()
    cmd_launcher = launcher_path.with_suffix(".cmd") if executable else Path()
    if launcher_path.suffix.lower() == ".exe" and cmd_launcher.exists():
        launcher_path = cmd_launcher

    configured_project_file = str(hms_config.get("project_file", "")).strip()
    if configured_project_file:
        project_file = config.resolve_path(project_path / configured_project_file)
    else:
        project_candidates = sorted(project_path.glob("*.hms")) if project_path.exists() else []
        project_file = project_candidates[0] if len(project_candidates) == 1 else Path()

    outlet_config: dict[str, Any] | None = config.hec_hms.get("outlet") or None

    if (
        config.simulation_mode
        or not executable
        or not command_template
        or not project_path.exists()
        or not project_file.exists()
        or not launcher_path.exists()
    ):
        routed_rows = _simulate_routing(mapped_rows, outlet_config=outlet_config)
        output_csv = run_path / "routed_output.csv"
        write_csv(output_csv, routed_rows)
        log_path = run_path / "hec_hms.log"
        log_path.write_text(
            "Simulation mode was used. Configure hec_hms.executable, project_path, project_file, run_name, "
            "and command_template to invoke the real HEC-HMS 4.12 model.\n",
            encoding="utf-8",
        )
        return {
            "status": "simulated",
            "output_csv": str(output_csv),
            "log_path": str(log_path),
            "message": "Simulation mode completed successfully.",
        }

    working_project = prepare_run_project(run_path, project_path, project_file)
    working_project_path = Path(working_project["project_path"])
    working_project_file = Path(working_project["project_file"])

    dss_result = write_mapped_rows_to_dss(
        mapped_rows=mapped_rows,
        run_dir=run_path,
        config=config,
        executable=executable,
        project_path=working_project_path,
        project_file=working_project_file,
    )

    script_file = run_path / "run_hms_compute.py"
    script_file.write_text(
        _build_hms_run_script(working_project_path, working_project_file, run_name),
        encoding="ascii",
    )

    command = command_template.format(
        executable=str(launcher_path),
        project_path=str(working_project_path),
        project_file=str(working_project_file),
        script_file=str(script_file),
        basin_name=basin_name,
        run_name=run_name,
        run_dir=str(run_path),
        input_csv=str(input_csv),
    )

    completed = subprocess.run(
        command,
        shell=True,
        text=True,
        capture_output=True,
        cwd=str(hms_root if hms_root.exists() else working_project_path),
    )

    log_path = run_path / "hec_hms.log"
    log_path.write_text(
        (completed.stdout or "") + "\n--- STDERR ---\n" + (completed.stderr or ""),
        encoding="utf-8",
    )

    if completed.returncode != 0:
        raise RuntimeError(
            f"HEC-HMS command failed with exit code {completed.returncode}. See {log_path}"
        )

    routed_rows = _simulate_routing(mapped_rows)
    dss_read_log = ""
    if outlet_config:
        try:
            outlet_rows, dss_read_log = read_outlet_from_dss(
                run_path, hms_root, working_project_path, working_project_file, config
            )
            routed_rows = routed_rows + outlet_rows
        except Exception as exc:
            existing = log_path.read_text(encoding="utf-8")
            log_path.write_text(f"{existing}\nOutlet DSS read failed: {exc}\n", encoding="utf-8")

    output_csv = run_path / "routed_output.csv"
    write_csv(output_csv, routed_rows)

    return {
        "status": "completed",
        "output_csv": str(output_csv),
        "log_path": str(log_path),
        "dss_read_log": dss_read_log,
        "message": (
            "HEC-HMS command completed successfully after writing "
            f"{dss_result['points_written']} inflow points across {dss_result['series_written']} series."
        ),
        "dss_file": dss_result["dss_file"],
        "dss_write_log": dss_result["dss_write_log"],
        "working_project_path": str(working_project_path),
        "working_project_file": str(working_project_file),
        "launcher_path": str(launcher_path),
        "script_file": str(script_file),
    }
