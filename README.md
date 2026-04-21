# BGC HEC-HMS Routing Runner

A Python-based runner for an existing routing-only `HEC-HMS 4.12` model.

## Current status
This repo now contains the initial implementation scaffold for:
- CSV ingestion for upstream discharge forecasts
- blocking validation for common time-series issues
- config-driven gauge mapping
- writing mapped inflow series into the real HMS input DSS file before launch
- headless run orchestration with a safe simulation fallback
- artifact archiving and retention cleanup
- a lightweight local dashboard with hydrograph previews
- replay metrics (`RMSE`, `NSE`)

## Expected input CSV
Required columns:
- `gauge_id`
- `timestamp`
- `discharge`

The file can contain a **continuous 30-day hourly discharge window**, where the earlier portion is observed flow and the trailing portion includes the operational **48-hour forecast**. Extra non-inflow series such as an observed outlet gage can remain in the CSV; the app will ignore them for HMS inflow mapping unless they are explicitly configured.

## Quick start
```powershell
python -m app.main run --csv examples/sample_forecast.csv --config config/model_config.yaml --trigger-time 2016-06-01T00:00:00+00:00
python -m app.main serve --config config/model_config.yaml --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in a browser.

> For historical test data, pass `--trigger-time` near the start of the forecast period so freshness checks are evaluated against the sample window rather than the current date.

## Notes
- The app runs in **simulation mode** by default until the real HEC-HMS project path and command template are configured.
- Place the real HMS project under `model/` or update `config/model_config.yaml`.
- For a real HEC-HMS run, prefer these fields in `hec_hms`:
  - `project_path`: folder containing the HMS project
  - `project_file`: the `.hms` project filename
  - `run_name`: the exact HMS run name from the `.run` file
  - `command_template`: for scripted headless runs, use `"{executable}" -s "{script_file}"`
- Outputs and logs are written under `artifacts/`.
