# SPEC: HEC-HMS Routing Runner

## 1. Purpose
Build a Python-based application that runs an existing routing-only HEC-HMS 4.12 basin using discharge forecasts produced externally. The application is triggered after an LSTM forecasting workflow completes, reads inflow discharges from CSV files, validates and maps those discharges to the model’s predefined HEC-HMS discharge gauges / source elements, executes the basin headlessly, and publishes routed outputs for downstream use and review.

## 2. Core decisions
- **Runtime:** Python service
- **Trigger:** external batch/shell script after LSTM completion
- **Primary input:** CSV in a folder
- **Scope:** one fixed basin
- **Time step:** hourly
- **Operational input window:** up to 30 days of hourly discharge data
- **Forecast horizon within that window:** typically 48 hours
- **Time zone:** Mountain Time
- **Units:** metric
- **Failure policy:** abort the entire run on validation failure
- **Outputs:** DSS, CSV/files, dashboard status and hydrographs
- **Audit:** preserve raw inputs, transformed series, and detailed logs
- **Retention:** configurable, default 1 week

## 3. Functional requirements
1. Accept a forecast CSV path from the calling script.
2. Validate required schema and time-series completeness for a continuous blended observed-plus-forecast discharge window.
3. Map external `gauge_id` values to predefined HMS inflow series.
4. Run the fixed HEC-HMS 4.12 basin headlessly.
5. Save transformed inputs, routed outputs, and run logs.
6. Expose live status and hydrograph previews.
7. Support replay with `RMSE` and `NSE`.

## 4. Initial implementation approach
The first code version in this repo provides:
- a CLI pipeline in `app/main.py`
- config loading from `config/model_config.yaml`
- CSV ingestion and validation in `app/services/`
- a simulation fallback until the real HMS command is wired in
- a lightweight dashboard served from `app/ui/dashboard.py`
- unit tests for validation and metrics in `tests/`

## 5. Next implementation milestone
Once the real HEC-HMS project is added, the remaining work is to wire in exact DSS pathnames and the final headless execution command for HMS 4.12.
