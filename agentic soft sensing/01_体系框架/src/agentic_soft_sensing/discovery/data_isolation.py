"""Timestamp-only outer boundary discovery; outer Si values are never materialized."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd

from ..config import dataset_config
from ..data.loaders import DatasetBundle


def _headers(ws):
    return [x.value for x in next(ws.iter_rows(min_row=1, max_row=1))]


def _times(ws, column: str) -> list[pd.Timestamp]:
    headers = _headers(ws); index = headers.index(column) + 1
    values = []
    for (value,) in ws.iter_rows(min_row=2, min_col=index, max_col=index, values_only=True):
        if value is None: continue
        values.append(pd.Timestamp(value))
    if not values or any(pd.isna(x) for x in values) or any(a >= b for a, b in zip(values, values[1:])):
        raise ValueError("Timestamp-only metadata is empty, invalid or not strictly increasing")
    return values


def _frame(ws, column: str, rows: int) -> pd.DataFrame:
    headers = _headers(ws); data = list(ws.iter_rows(min_row=2, max_row=rows + 1, values_only=True))
    frame = pd.DataFrame(data, columns=headers); frame = frame.loc[:, [c for c in frame.columns if c is not None and not str(c).startswith("Unnamed")]]
    frame[column] = pd.to_datetime(frame[column], errors="raise")
    return frame


def load_development_mendeley(data_root: Path, lags: list[int], cfg: dict[str, Any]) -> tuple[DatasetBundle, np.ndarray, pd.Timestamp, dict[str, Any]]:
    meta = dataset_config()["mendeley_blast_furnace"]; base = data_root / meta["data_root_relative"]; first = base / meta["process_file"]
    if not first.exists(): raise FileNotFoundError(first)
    wb = openpyxl.load_workbook(first, read_only=True, data_only=True)
    process_times = _times(wb[meta["process_sheet"]], meta["timestamp_column"]); label_times = _times(wb[meta["label_sheet"]], meta["timestamp_column"])
    process = np.asarray(process_times, dtype="datetime64[ns]"); labels = np.asarray(label_times, dtype="datetime64[ns]")
    horizon = int(cfg.get("horizon_minutes", 60)); sensor_delay = int(cfg.get("sensor_delay_minutes", 0)); history = int(cfg.get("history_window_hours", 6)); min_sensor = int(cfg.get("min_sensor_rows", 6)); min_labels = int(cfg.get("min_released_labels", 3))
    origins = labels - np.timedelta64(horizon, "m"); cutoff_sensor = origins - np.timedelta64(sensor_delay, "m")
    end = np.searchsorted(process, cutoff_sensor, side="right"); start = np.searchsorted(process, cutoff_sensor - np.timedelta64(history, "h"), side="right"); eligible = (end > 0) & (end - start >= min_sensor)
    for lag in lags: eligible &= np.searchsorted(labels + np.timedelta64(int(lag), "m"), origins, side="right") >= min_labels
    common = labels[eligible]; outer_end = int(len(common) * float(cfg.get("split", {}).get("train", .70)))
    if not 0 < outer_end < len(common): raise ValueError("Invalid outer development boundary")
    cutoff = pd.Timestamp(common[outer_end - 1]); label_rows = int(np.searchsorted(labels, cutoff.to_datetime64(), side="right")); process_rows = int(np.searchsorted(process, cutoff.to_datetime64(), side="right"))
    # Only development rows are requested from the workbook after timestamp-only boundary selection.
    process_frame = _frame(wb[meta["process_sheet"]], meta["timestamp_column"], process_rows); labels_frame = _frame(wb[meta["label_sheet"]], meta["timestamp_column"], label_rows)
    if list(labels_frame.columns) != [meta["timestamp_column"], meta["target_column"]]: raise ValueError("Unexpected Mendeley label schema")
    symbols = pd.DataFrame(list(wb[meta["symbol_sheet"]].iter_rows(min_row=1, values_only=True)), columns=["symbol", "description"])
    wb.close()
    raw = {"first": first, "second": base / meta["subset_file"], "attributes": base / meta["attribute_file"]}
    for path in raw.values():
        if not path.exists(): raise FileNotFoundError(path)
    bundle = DatasetBundle("mendeley_blast_furnace", process_frame, labels_frame, symbols, raw, meta)
    info = {"common_targets": len(common), "development_targets": outer_end, "development_target_cutoff": str(cutoff), "outer_label_values_materialized": False, "outer_timestamp_metadata_only": True, "development_label_rows_materialized": label_rows, "development_process_rows_materialized": process_rows, "outer_label_rows_not_materialized": len(labels) - label_rows, "outer_process_rows_not_materialized": len(process) - process_rows}
    return bundle, common, cutoff, info
