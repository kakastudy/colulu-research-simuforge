from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import dataset_config


@dataclass
class DatasetBundle:
    dataset_id: str
    process: pd.DataFrame
    labels: pd.DataFrame
    symbols: pd.DataFrame
    raw_files: dict[str, Path]
    metadata: dict[str, Any]
    subset_process: pd.DataFrame | None = None
    subset_labels: pd.DataFrame | None = None
    workbook: pd.DataFrame | None = None
    csv: pd.DataFrame | None = None


def _require(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Required data file not found: {path}")
    return path


def _clean_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.dropna(axis=1, how="all").copy()


def _parse_time(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    frame = frame.copy()
    frame[column] = pd.to_datetime(frame[column], errors="raise")
    if frame[column].isna().any():
        raise ValueError(f"Missing timestamps in {column}")
    if frame[column].duplicated().any():
        raise ValueError(f"Duplicate timestamps in {column}")
    if not frame[column].is_monotonic_increasing:
        raise ValueError(f"Timestamps are not chronological in {column}")
    return frame


def load_mendeley(data_root: Path) -> DatasetBundle:
    cfg = dataset_config()["mendeley_blast_furnace"]
    base = data_root / cfg["data_root_relative"]
    first = _require(base / cfg["process_file"])
    second = _require(base / cfg["subset_file"])
    attribute = _require(base / cfg["attribute_file"])
    process = _parse_time(_clean_frame(pd.read_excel(first, sheet_name=cfg["process_sheet"])), cfg["timestamp_column"])
    labels = _parse_time(_clean_frame(pd.read_excel(first, sheet_name=cfg["label_sheet"])), cfg["timestamp_column"])
    subset_process = _parse_time(_clean_frame(pd.read_excel(second, sheet_name=cfg["process_sheet"])), cfg["timestamp_column"])
    subset_labels = _parse_time(_clean_frame(pd.read_excel(second, sheet_name=cfg["label_sheet"])), cfg["timestamp_column"])
    symbols = pd.read_excel(first, sheet_name=cfg["symbol_sheet"], header=None, names=["symbol", "description"])
    if set(process.columns) != {"dt", *symbols["symbol"].dropna().tolist()} - {"Si"}:
        raise ValueError("Mendeley process columns do not match symbol dictionary")
    if list(labels.columns) != ["dt", "Si"]:
        raise ValueError(f"Unexpected Mendeley label schema: {list(labels.columns)}")
    return DatasetBundle(
        dataset_id="mendeley_blast_furnace", process=process, labels=labels, symbols=symbols,
        raw_files={"first": first, "second": second, "attributes": attribute}, metadata=cfg,
        subset_process=subset_process, subset_labels=subset_labels,
    )


def load_zju(data_root: Path) -> DatasetBundle:
    cfg = dataset_config()["zju_ironmaking"]
    base = data_root / cfg["data_root_relative"]
    workbook_path = _require(base / cfg["process_file"])
    csv_path = _require(base / cfg["csv_file"])
    workbook = _parse_time(_clean_frame(pd.read_excel(workbook_path)), cfg["timestamp_column"])
    csv = pd.read_csv(csv_path, encoding="utf-8-sig")
    if "SI" not in workbook or "Fomer SI" not in workbook:
        raise ValueError("ZJU workbook is missing SI or Fomer SI")
    process = workbook.drop(columns=["SI", "Fomer SI"]).copy()
    labels = workbook[[cfg["timestamp_column"], cfg["target_column"]]].copy()
    symbols = pd.DataFrame({"symbol": workbook.columns.tolist(), "description": ["unit not specified" for _ in workbook.columns]})
    return DatasetBundle(
        dataset_id="zju_ironmaking", process=process, labels=labels, symbols=symbols,
        raw_files={"workbook": workbook_path, "csv": csv_path}, metadata=cfg,
        workbook=workbook, csv=csv,
    )
