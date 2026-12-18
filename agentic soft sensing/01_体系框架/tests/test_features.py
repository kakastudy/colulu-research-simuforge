from pathlib import Path

import numpy as np
import pandas as pd

from agentic_soft_sensing.data.features import build_mendeley_features
from agentic_soft_sensing.data.loaders import DatasetBundle


def synthetic_bundle():
    start = pd.Timestamp("2020-01-01")
    process = pd.DataFrame({"dt": [start + pd.Timedelta(hours=i) for i in range(12)], "x": list(range(12))})
    labels = pd.DataFrame({"dt": [start + pd.Timedelta(minutes=30 + 60 * i) for i in range(11)], "Si": list(range(11))})
    symbols = pd.DataFrame({"symbol": ["x", "Si", "dt"], "description": ["sensor x, %", "Si content, %", "date and time"]})
    return DatasetBundle("mendeley_blast_furnace", process, labels, symbols, {}, {}, None, None, None, None)


def test_no_future_sensor_or_target_label():
    result = build_mendeley_features(synthetic_bundle(), horizon_minutes=60, label_release_lag_minutes=120)
    row = result.frame[result.frame["target_time"] == pd.Timestamp("2020-01-01 08:30")].iloc[0]
    assert row["origin_time"] == pd.Timestamp("2020-01-01 07:30")
    assert row["latest__x"] == 7
    assert row["mean6h__x"] == 4.5
    assert row["last_si"] == 5
    assert row["si_mean_3"] == 4
    assert row["sensor_age_minutes"] == 30
    assert row["target"] == 8


def test_zero_release_lag_includes_label_available_at_origin():
    result = build_mendeley_features(synthetic_bundle(), horizon_minutes=60, label_release_lag_minutes=0)
    row = result.frame[result.frame["target_time"] == pd.Timestamp("2020-01-01 08:30")].iloc[0]
    assert row["last_si"] == 7


def test_insufficient_history_is_recorded():
    result = build_mendeley_features(synthetic_bundle(), horizon_minutes=60, label_release_lag_minutes=120, min_released_labels=6)
    assert result.skipped["insufficient_sensor_history"] > 0
    assert result.skipped["insufficient_released_labels"] > 0
