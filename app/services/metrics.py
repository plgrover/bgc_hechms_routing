from __future__ import annotations

from math import sqrt
from typing import Iterable

from app.models import ForecastRecord


def rmse(observed: Iterable[float], simulated: Iterable[float]) -> float:
    observed_list = list(observed)
    simulated_list = list(simulated)
    if not observed_list or len(observed_list) != len(simulated_list):
        raise ValueError("Observed and simulated series must be non-empty and the same length.")

    mse = sum((obs - sim) ** 2 for obs, sim in zip(observed_list, simulated_list)) / len(observed_list)
    return sqrt(mse)


def nse(observed: Iterable[float], simulated: Iterable[float]) -> float:
    observed_list = list(observed)
    simulated_list = list(simulated)
    if not observed_list or len(observed_list) != len(simulated_list):
        raise ValueError("Observed and simulated series must be non-empty and the same length.")

    mean_observed = sum(observed_list) / len(observed_list)
    denominator = sum((value - mean_observed) ** 2 for value in observed_list)
    if denominator == 0:
        return 0.0

    numerator = sum((obs - sim) ** 2 for obs, sim in zip(observed_list, simulated_list))
    return 1 - (numerator / denominator)


def compute_aligned_metrics(
    observed_map: dict[str, list[ForecastRecord]],
    simulated_map: dict[str, list[ForecastRecord]],
) -> dict[str, float]:
    observed_values: list[float] = []
    simulated_values: list[float] = []

    for gauge_id, observed_records in observed_map.items():
        simulated_records = simulated_map.get(gauge_id, [])
        lookup = {record.timestamp: record.discharge for record in simulated_records}
        for record in observed_records:
            if record.timestamp in lookup:
                observed_values.append(record.discharge)
                simulated_values.append(lookup[record.timestamp])

    if not observed_values:
        return {}

    return {
        "rmse": round(rmse(observed_values, simulated_values), 4),
        "nse": round(nse(observed_values, simulated_values), 4),
    }
