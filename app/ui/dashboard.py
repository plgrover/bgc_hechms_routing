from __future__ import annotations

import csv
import html
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from app.services.export import load_run_summaries


def _read_series(csv_path: Path) -> dict[str, list[tuple[str, float]]]:
    if not csv_path.exists():
        return {}

    grouped: dict[str, list[tuple[str, float]]] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            gauge_id = str(row.get("gauge_id", "unknown"))
            grouped.setdefault(gauge_id, []).append(
                (str(row.get("timestamp", "")), float(row.get("discharge", 0.0)))
            )
    return grouped


def _epoch(ts: str) -> float:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _build_svg(
    simulated: dict[str, list[tuple[str, float]]],
    observed: dict[str, list[tuple[str, float]]] | None = None,
) -> str:
    obs = observed or {}
    if not simulated and not obs:
        return "<p>No hydrograph data available yet.</p>"

    width, height, padding = 760, 240, 30
    colors = ["#2563eb", "#16a34a", "#dc2626", "#7c3aed", "#ea580c", "#0891b2"]

    all_gauge_ids = sorted(set(list(simulated.keys()) + list(obs.keys())))
    gauge_color = {gid: colors[i % len(colors)] for i, gid in enumerate(all_gauge_ids)}

    all_points = [
        (_epoch(ts), val)
        for series in (simulated, obs)
        for rows in series.values()
        for ts, val in rows
    ]
    min_epoch = min(p[0] for p in all_points)
    max_epoch = max(p[0] for p in all_points)
    epoch_span = max(max_epoch - min_epoch, 1.0)

    all_vals = [p[1] for p in all_points]
    min_val, max_val = min(all_vals), max(all_vals)
    val_span = max(max_val - min_val, 1.0)

    def _x(ts: str) -> float:
        return padding + ((_epoch(ts) - min_epoch) / epoch_span) * (width - 2 * padding)

    def _y(val: float) -> float:
        return height - padding - ((val - min_val) / val_span) * (height - 2 * padding)

    def _pts(rows: list[tuple[str, float]]) -> str:
        if len(rows) == 1:
            return f"{_x(rows[0][0]):.1f},{_y(rows[0][1]):.1f}"
        return " ".join(f"{_x(ts):.1f},{_y(v):.1f}" for ts, v in rows)

    lines: list[str] = []
    legend: list[str] = []

    for gid, rows in sorted(simulated.items()):
        c = gauge_color[gid]
        lines.append(f'<polyline fill="none" stroke="{c}" stroke-width="2" points="{_pts(rows)}" />')
        legend.append(f'<span style="margin-right:14px;color:{c};">&#9632; {html.escape(gid)}</span>')

    for gid, rows in sorted(obs.items()):
        c = gauge_color[gid]
        lines.append(
            f'<polyline fill="none" stroke="{c}" stroke-width="1.5" '
            f'stroke-dasharray="6,3" points="{_pts(rows)}" />'
        )
        legend.append(
            f'<span style="margin-right:14px;color:{c};">&#9135; {html.escape(gid)} (observed)</span>'
        )

    return (
        f"<div style='margin-bottom:6px;font-size:0.85em;'>{''.join(legend)}</div>"
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" '
        f'style="background:#fff;border:1px solid #d1d5db;border-radius:8px;">'
        f'<line x1="{padding}" y1="{height-padding}" x2="{width-padding}" y2="{height-padding}" stroke="#6b7280" />'
        f'<line x1="{padding}" y1="{padding}" x2="{padding}" y2="{height-padding}" stroke="#6b7280" />'
        f"{''.join(lines)}"
        f"</svg>"
    )


def render_index(artifacts_dir: str | Path) -> str:
    summaries = load_run_summaries(artifacts_dir)
    latest = summaries[0] if summaries else None

    simulated: dict[str, list[tuple[str, float]]] = {}
    observed: dict[str, list[tuple[str, float]]] = {}

    if latest:
        if latest.get("output_csv"):
            simulated = _read_series(Path(latest["output_csv"]))
        if latest.get("observed_csv"):
            observed = _read_series(Path(latest["observed_csv"]))

    hydrograph = _build_svg(simulated, observed) if (simulated or observed) else "<p>No routed output available yet.</p>"

    metrics = latest.get("metrics", {}) if latest else {}
    metrics_html = ""
    if metrics:
        rmse_val = metrics.get("rmse", "N/A")
        nse_val = metrics.get("nse", "N/A")
        rmse_str = f"{rmse_val:.3f} m\u00b3/s" if isinstance(rmse_val, (int, float)) else str(rmse_val)
        nse_str = f"{nse_val:.4f}" if isinstance(nse_val, (int, float)) else str(nse_val)
        metrics_html = (
            '<div class="card">'
            "<h2>Replay metrics</h2>"
            f"<p><strong>RMSE:</strong> {html.escape(rmse_str)}"
            f"&nbsp;&nbsp;&nbsp;<strong>NSE:</strong> {html.escape(nse_str)}</p>"
            "</div>"
        )

    rows_html = "".join(
        "<tr>"
        f"<td>{html.escape(item.get('run_id', ''))}</td>"
        f"<td>{html.escape(item.get('status', ''))}</td>"
        f"<td>{html.escape(item.get('started_at', ''))}</td>"
        f"<td>{html.escape(item.get('message', ''))}</td>"
        "</tr>"
        for item in summaries[:10]
    )
    if not rows_html:
        rows_html = '<tr><td colspan="4">No runs recorded yet.</td></tr>'

    latest_status = html.escape(latest.get("status", "No runs yet") if latest else "No runs yet")
    latest_message = html.escape(
        latest.get("message", "Run `python -m app.main run ...` to populate the dashboard.")
        if latest
        else "Run `python -m app.main run ...` to populate the dashboard."
    )

    return f"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>BGC HEC-HMS Routing Runner</title>
  <style>
    body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; background: #f9fafb; color: #111827; }}
    .card {{ background: white; padding: 16px; border-radius: 10px; margin-bottom: 18px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border-bottom: 1px solid #e5e7eb; padding: 8px; text-align: left; }}
    th {{ background: #f3f4f6; }}
    code {{ background: #f3f4f6; padding: 2px 4px; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>BGC HEC-HMS Routing Runner</h1>
    <p><strong>Latest status:</strong> {latest_status}</p>
    <p>{latest_message}</p>
  </div>

  <div class="card">
    <h2>Latest hydrograph preview</h2>
    {hydrograph}
  </div>

  {metrics_html}

  <div class="card">
    <h2>Recent runs</h2>
    <table>
      <thead>
        <tr><th>Run ID</th><th>Status</th><th>Started</th><th>Message</th></tr>
      </thead>
      <tbody>
        {rows_html}
      </tbody>
    </table>
  </div>
</body>
</html>
"""


def serve_dashboard(artifacts_dir: str | Path, host: str = "127.0.0.1", port: int = 8000) -> None:
    artifacts = Path(artifacts_dir)
    artifacts.mkdir(parents=True, exist_ok=True)

    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if urlparse(self.path).path not in {"/", "/index.html"}:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"Not found")
                return

            payload = render_index(artifacts)
            encoded = payload.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format, *args):  # noqa: A003
            return

    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"Dashboard serving at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Dashboard stopped.")
    finally:
        server.server_close()
