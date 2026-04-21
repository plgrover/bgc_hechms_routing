from __future__ import annotations

import json
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from app.services.ingest import load_timezone


def _parse_dss_file_name(project_file: Path) -> str:
    for line in project_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("DSS File Name:"):
            return stripped.split(":", 1)[1].strip()
    raise ValueError(f"Could not locate 'DSS File Name' in project file: {project_file}")


def resolve_dss_file(config, project_path: Path, project_file: Path) -> Path:
    configured = str(config.hec_hms.get("dss_file", "")).strip()
    if configured:
        candidate = Path(configured)
        if candidate.is_absolute():
            return candidate
        return (project_path / candidate).resolve()

    discovered = _parse_dss_file_name(project_file)
    return (project_path / discovered).resolve()


def prepare_run_project(run_dir: str | Path, project_path: Path, project_file: Path) -> dict[str, str]:
    """Copy the HMS project to a per-run working directory.

    Args:
        run_dir: Directory for this run's artifacts.
        project_path: Path to the original HMS project directory.
        project_file: Path to the .hms project file.

    Returns:
        Dict with working project path, project file, and original project path.
    """
    run_path = Path(run_dir)
    working_project_path = run_path / "hms_project"
    if working_project_path.exists():
        shutil.rmtree(working_project_path, ignore_errors=True)
    shutil.copytree(project_path, working_project_path)

    working_project_file = working_project_path / project_file.name
    return {
        "project_path": str(working_project_path),
        "project_file": str(working_project_file),
        "original_project_path": str(project_path),
    }


def build_dss_payload(mapped_rows: list[dict[str, Any]], dss_file: Path) -> dict[str, Any]:
    if not mapped_rows:
        raise ValueError("No mapped inflow rows were provided for DSS writing.")

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in mapped_rows:
        pathname = str(row.get("dss_pathname", "")).strip()
        if pathname:
            grouped[pathname].append(row)

    if not grouped:
        raise ValueError("No DSS pathnames were found in the mapped inflow rows.")

    payload: dict[str, Any] = {"dss_file": str(dss_file), "series": []}
    for pathname, rows in sorted(grouped.items()):
        ordered = sorted(rows, key=lambda item: str(item["timestamp"]))
        start_dt = datetime.fromisoformat(str(ordered[0]["timestamp"]).replace("Z", "+00:00"))
        payload["series"].append(
            {
                "pathname": pathname,
                "source_gauge_id": str(ordered[0].get("source_gauge_id", "")),
                "source_element": str(ordered[0].get("source_element", "")),
                "start_date": start_dt.strftime("%d%b%Y"),
                "start_time": start_dt.strftime("%H%M"),
                "interval_minutes": 60,
                "units": str(ordered[0].get("dss_units") or "M3/S"),
                "data_type": str(ordered[0].get("data_type") or "INST-VAL"),
                "values": [float(row["discharge"]) for row in ordered],
            }
        )

    return payload


def _build_jython_script() -> str:
    return """
import json
import sys
from hec.heclib.dss import HecDss
from hec.io import TimeSeriesContainer
from hec.heclib.util import HecTime

payload_path = sys.argv[1]
with open(payload_path, 'r') as handle:
    payload = json.load(handle)

dss = HecDss.open(payload['dss_file'])
try:
    for series in payload['series']:
        values = [float(value) for value in series['values']]
        interval = int(series.get('interval_minutes', 60))
        start = HecTime(series['start_date'], series['start_time'])
        times = []
        for index in range(len(values)):
            current = HecTime(start)
            current.add(index * interval)
            times.append(current.value())

        tsc = TimeSeriesContainer()
        tsc.fullName = series['pathname']
        tsc.interval = interval
        tsc.times = times
        tsc.values = values
        tsc.numberValues = len(values)
        tsc.units = series.get('units', 'M3/S')
        tsc.type = series.get('data_type', 'INST-VAL')
        dss.put(tsc)
        print('WROTE {0} points to {1}'.format(tsc.numberValues, tsc.fullName))
finally:
    dss.done()
""".strip()


def _parse_run_dss_file(run_file: Path, run_name: str) -> str:
    """Extract the DSS output filename for a named run from a .run file."""
    in_run = False
    for line in run_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("Run:") and stripped.split(":", 1)[1].strip() == run_name:
            in_run = True
        elif in_run and stripped.startswith("DSS File:"):
            return stripped.split(":", 1)[1].strip()
        elif in_run and stripped == "End:":
            break
    raise ValueError(f"Could not find DSS File for run '{run_name}' in {run_file}")


def _parse_hms_timezone(project_file: Path) -> str:
    """Extract Time Zone ID from a .hms project file."""
    for line in project_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("Time Zone ID:"):
            return stripped.split(":", 1)[1].strip()
    return "UTC"


def _build_dss_reader_script() -> str:
    return """
import json
import sys
from datetime import datetime, timedelta
from hec.heclib.dss import HecDss
from hec.heclib.util import HecTime

dss_file = sys.argv[1]
element_name = sys.argv[2].upper()
dss_variable = sys.argv[3].upper()
output_path = sys.argv[4]

def hectime_to_iso(t):
    base = datetime(t.year(), t.month(), t.day())
    dt = base + timedelta(hours=t.hour(), minutes=t.minute())
    return dt.strftime('%Y-%m-%dT%H:%M:%S')

dss = HecDss.open(dss_file)
try:
    catalog = list(dss.getPathnameList())
    matched_paths = []
    for path in catalog:
        parts = path.split('/')
        if len(parts) >= 4 and parts[2].upper() == element_name and parts[3].upper() == dss_variable:
            matched_paths.append(path)
    seen_ts = set()
    results = []
    for matched_path in matched_paths:
        tsc = dss.get(matched_path, True)
        if tsc and tsc.numberValues > 0:
            for i in range(tsc.numberValues):
                t = HecTime()
                t.set(tsc.times[i])
                ts_str = hectime_to_iso(t)
                if ts_str not in seen_ts:
                    seen_ts.add(ts_str)
                    results.append({'timestamp': ts_str, 'discharge': float(tsc.values[i])})
    results.sort(key=lambda r: r['timestamp'])
    with open(output_path, 'w') as f:
        json.dump(results, f)
    print('READ {} points from {} paths'.format(len(results), len(matched_paths)))
finally:
    dss.done()
""".strip()


def _run_jython_script(
    hms_root: Path,
    script_path: Path,
    script_args: list[str],
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    jars = f"{hms_root / 'hms.jar'};{hms_root / 'lib' / '*'}"
    classpath = f"{hms_root / 'lib' / 'jython-standalone-2.7.2.jar'};{jars}"
    java_exe = hms_root / 'jre' / 'bin' / 'java.exe'
    java_library_path = f"{hms_root / 'bin'};{hms_root / 'bin' / 'gdal'};{hms_root / 'bin' / 'hdf'}"

    return subprocess.run(
        [
            str(java_exe),
            f"-Dpython.path={jars}",
            f"-Djava.library.path={java_library_path}",
            "-classpath",
            classpath,
            "org.python.util.jython",
            str(script_path),
            *script_args,
        ],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=False,
    )


def _run_jython_writer(hms_root: Path, script_path: Path, payload_path: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return _run_jython_script(hms_root, script_path, [str(payload_path)], cwd)


def _parse_run_control_name(run_file: Path, run_name: str) -> str:
    """Extract the control specification name for a named run from a .run file."""
    in_run = False
    for line in run_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("Run:") and stripped.split(":", 1)[1].strip() == run_name:
            in_run = True
        elif in_run and stripped.startswith("Control:"):
            return stripped.split(":", 1)[1].strip()
        elif in_run and stripped == "End:":
            break
    raise ValueError(f"Could not find Control for run '{run_name}' in {run_file}")


def _parse_hms_control_filename(project_file: Path, control_name: str) -> str:
    """Extract the .control filename for a named control from the .hms project file."""
    in_control = False
    for line in project_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("Control:") and stripped.split(":", 1)[1].strip() == control_name:
            in_control = True
        elif in_control and stripped.startswith("FileName:"):
            return stripped.split(":", 1)[1].strip()
        elif in_control and stripped == "End:":
            break
    raise ValueError(f"Could not find control '{control_name}' in {project_file}")


def _update_control_spec(control_file: Path, start_dt: datetime, end_dt: datetime) -> None:
    """Overwrite Start/End Date and Time in a control specification file.

    Args:
        control_file: Path to the .control file to update.
        start_dt: Timezone-aware datetime for the simulation start.
        end_dt: Timezone-aware datetime for the simulation end.
    """
    def _hms_date(dt: datetime) -> str:
        return f"{dt.day} {dt.strftime('%B')} {dt.year}"

    def _hms_time(dt: datetime) -> str:
        return dt.strftime("%H:%M")

    lines = control_file.read_text(encoding="utf-8").splitlines()
    updated = []
    for line in lines:
        stripped = line.strip()
        indent = line[: len(line) - len(line.lstrip())]
        if stripped.startswith("Start Date:"):
            updated.append(f"{indent}Start Date: {_hms_date(start_dt)}")
        elif stripped.startswith("Start Time:"):
            updated.append(f"{indent}Start Time: {_hms_time(start_dt)}")
        elif stripped.startswith("End Date:"):
            updated.append(f"{indent}End Date: {_hms_date(end_dt)}")
        elif stripped.startswith("End Time:"):
            updated.append(f"{indent}End Time: {_hms_time(end_dt)}")
        else:
            updated.append(line)
    control_file.write_text("\n".join(updated) + "\n", encoding="utf-8")


def _update_gage_files(project_path: Path, sim_start: datetime, sim_end: datetime) -> None:
    """Update Start/End Time entries in all .gage files to cover the simulation window.

    Each gage variant declares explicit Start Time / End Time entries. HMS enforces these
    boundaries and will report missing data if the simulation window exceeds them. This
    function rewrites every entry whose year matches sim_start.year.

    Args:
        project_path: Path to the working HMS project directory.
        sim_start: Timezone-aware simulation start datetime.
        sim_end: Timezone-aware simulation end datetime.
    """
    def _gage_dt(dt: datetime) -> str:
        return f"{dt.day} {dt.strftime('%B')} {dt.year}, {dt.strftime('%H:%M')}"

    target_year = sim_start.year
    new_start = _gage_dt(sim_start)
    new_end = _gage_dt(sim_end)

    for gage_file in project_path.glob("*.gage"):
        lines = gage_file.read_text(encoding="utf-8").splitlines()
        updated: list[str] = []
        update_next_end = False
        for line in lines:
            stripped = line.strip()
            indent = line[: len(line) - len(line.lstrip())]
            if stripped.startswith("Start Time:"):
                update_next_end = False
                try:
                    date_part = stripped.split(":", 1)[1].strip().split(",")[0].strip()
                    year = int(date_part.split()[-1])
                    if year == target_year:
                        updated.append(f"{indent}Start Time: {new_start}")
                        update_next_end = True
                        continue
                except (ValueError, IndexError):
                    pass
                updated.append(line)
            elif stripped.startswith("End Time:") and update_next_end:
                updated.append(f"{indent}End Time: {new_end}")
                update_next_end = False
            else:
                updated.append(line)
        gage_file.write_text("\n".join(updated) + "\n", encoding="utf-8")


def write_mapped_rows_to_dss(
    mapped_rows: list[dict[str, Any]],
    run_dir: str | Path,
    config,
    executable: str,
    project_path: Path,
    project_file: Path,
) -> dict[str, Any]:
    run_path = Path(run_dir)
    hms_root = Path(executable).resolve().parent
    dss_file = project_path / "runtime_input.dss"

    hms_tz_name = _parse_hms_timezone(project_file)
    hms_tz = load_timezone(hms_tz_name)

    all_timestamps = [
        datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
        for row in mapped_rows
    ]
    sim_start = min(all_timestamps).astimezone(hms_tz)
    sim_end = max(all_timestamps).astimezone(hms_tz)

    original_dss_name = _parse_dss_file_name(project_file)
    run_name = str(config.hec_hms.get("run_name", "")).strip()
    run_files = sorted(project_path.glob("*.run"))
    if run_name and run_files:
        control_name = _parse_run_control_name(run_files[0], run_name)
        control_filename = _parse_hms_control_filename(project_file, control_name)
        control_file = project_path / control_filename
        if control_file.exists():
            _update_control_spec(control_file, sim_start, sim_end)
            _update_gage_files(project_path, sim_start, sim_end)
            logger.info(
                f"Control spec and gage windows updated: {sim_start.strftime('%d %b %Y %H:%M')} "
                f"to {sim_end.strftime('%d %b %Y %H:%M')} ({hms_tz_name})"
            )
        else:
            logger.warning(f"Control file not found in working project: {control_file}")
    else:
        logger.warning("run_name not configured — control spec not updated")

    converted_rows = []
    for row in mapped_rows:
        ts = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
        converted_rows.append({**row, "timestamp": ts.astimezone(hms_tz).isoformat()})

    payload = build_dss_payload(converted_rows, dss_file)
    payload_path = run_path / "dss_input_payload.json"
    payload_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    script_path = run_path / "write_inflows_to_dss.py"
    script_path.write_text(_build_jython_script(), encoding="utf-8")

    completed = _run_jython_writer(hms_root, script_path, payload_path, project_path)
    log_path = run_path / "dss_write.log"
    log_path.write_text(
        (completed.stdout or "") + "\n--- STDERR ---\n" + (completed.stderr or ""),
        encoding="utf-8",
    )

    if completed.returncode != 0:
        raise RuntimeError(f"Failed to write inflow series to DSS. See {log_path}")

    # Replace the original input DSS in the working project with the newly written data.
    # HMS reads inflow data from the DSS declared in the .gage files (original_dss_name),
    # so we overwrite it with runtime_input.dss to avoid record-conflict write errors.
    gage_dss = project_path / original_dss_name
    shutil.copy2(dss_file, gage_dss)

    return {
        "dss_file": str(gage_dss),
        "dss_write_log": str(log_path),
        "series_written": len(payload["series"]),
        "points_written": sum(len(series["values"]) for series in payload["series"]),
    }


def read_outlet_from_dss(
    run_dir: Path,
    hms_root: Path,
    working_project_path: Path,
    working_project_file: Path,
    config,
) -> tuple[list[dict[str, Any]], str]:
    """Read the outlet element flow from the HMS output DSS after a compute run.

    Args:
        run_dir: Directory for generated scripts and logs.
        hms_root: Root directory of the HEC-HMS installation.
        working_project_path: Path to the copied working HMS project.
        working_project_file: Path to the .hms project file in the working copy.
        config: AppConfig providing outlet element name, gauge ID, run name, and timezone.

    Returns:
        Tuple of (outlet rows for routed_output.csv, dss_read.log path string).

    Raises:
        FileNotFoundError: If the .run file or output DSS file is missing.
        RuntimeError: If the Jython DSS reader exits with a non-zero code.
    """
    outlet_cfg = config.hec_hms.get("outlet", {})
    outlet_element = str(outlet_cfg.get("element_name", "")).strip()
    outlet_gauge_id = str(outlet_cfg.get("gauge_id", "")).strip()
    run_name = str(config.hec_hms.get("run_name", "")).strip()

    run_files = sorted(working_project_path.glob("*.run"))
    if not run_files:
        raise FileNotFoundError(f"No .run file found in {working_project_path}")
    output_dss_name = _parse_run_dss_file(run_files[0], run_name)
    output_dss_file = working_project_path / output_dss_name
    if not output_dss_file.exists():
        raise FileNotFoundError(f"HMS output DSS not found: {output_dss_file}")

    script_path = run_dir / "read_outlet_from_dss.py"
    script_path.write_text(_build_dss_reader_script(), encoding="ascii")

    outlet_json_path = run_dir / "outlet_raw.json"
    completed = _run_jython_script(
        hms_root,
        script_path,
        [str(output_dss_file), outlet_element, "FLOW", str(outlet_json_path)],
        working_project_path,
    )

    log_path = run_dir / "dss_read.log"
    log_path.write_text(
        (completed.stdout or "") + "\n--- STDERR ---\n" + (completed.stderr or ""),
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(f"Failed to read outlet from DSS. See {log_path}")

    raw: list[dict[str, Any]] = json.loads(outlet_json_path.read_text(encoding="utf-8"))
    if not raw:
        return [], str(log_path)

    hms_tz = load_timezone(_parse_hms_timezone(working_project_file))
    app_tz = load_timezone(config.timezone_name)

    rows: list[dict[str, Any]] = []
    for item in raw:
        naive_dt = datetime.fromisoformat(item["timestamp"])
        aware_dt = naive_dt.replace(tzinfo=hms_tz).astimezone(app_tz)
        rows.append(
            {
                "gauge_id": outlet_gauge_id,
                "timestamp": aware_dt.isoformat(),
                "discharge": round(float(item["discharge"]), 3),
                "source_gauge_id": outlet_element,
                "mode": "completed",
            }
        )
    return rows, str(log_path)
