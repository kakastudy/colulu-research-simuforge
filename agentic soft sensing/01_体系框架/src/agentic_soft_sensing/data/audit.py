from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..provenance import sha256
from .loaders import DatasetBundle, load_mendeley, load_zju


def _frame_summary(frame: pd.DataFrame, timestamp: str, target: str | None = None) -> dict[str, Any]:
    result = {"rows": len(frame), "columns": list(frame.columns), "start": str(frame[timestamp].min()), "end": str(frame[timestamp].max()), "unique_timestamps": int(frame[timestamp].nunique()), "duplicate_timestamps": int(frame[timestamp].duplicated().sum()), "chronological": bool(frame[timestamp].is_monotonic_increasing), "missing": {k: int(v) for k, v in frame.isna().sum().items() if v}, "interval_min": str(frame[timestamp].diff().min()), "interval_max": str(frame[timestamp].diff().max())}
    if target and target in frame:
        values = frame[target]
        result["target_summary"] = {"min": float(values.min()), "max": float(values.max()), "mean": float(values.mean()), "std": float(values.std()), "zero_count": int((values == 0).sum())}
    return result


def _hashes(bundle: DatasetBundle) -> dict[str, dict[str, Any]]:
    expected = bundle.metadata.get("expected_sha256", {})
    result = {}
    for name, path in bundle.raw_files.items():
        actual = sha256(path)
        result[name] = {"path": str(path), "bytes": path.stat().st_size, "sha256": actual, "expected_sha256": expected.get(name), "matches_expected": (actual == expected[name]) if name in expected else None}
    return result


def audit_mendeley(bundle: DatasetBundle) -> dict[str, Any]:
    process = _frame_summary(bundle.process, "dt")
    labels = _frame_summary(bundle.labels, "dt", "Si")
    subset_process = _frame_summary(bundle.subset_process, "dt")
    subset_labels = _frame_summary(bundle.subset_labels, "dt", "Si")
    overlap_process = bundle.process.merge(bundle.subset_process, on="dt", suffixes=("_first", "_second"))
    overlap_labels = bundle.labels.merge(bundle.subset_labels, on="dt", suffixes=("_first", "_second"))
    process_cols = [c for c in bundle.process.columns if c != "dt"]
    equal_process = {c: int((overlap_process[c + "_first"] == overlap_process[c + "_second"]).sum()) for c in process_cols}
    equal_labels = int((overlap_labels["Si_first"] == overlap_labels["Si_second"]).sum())
    states = {k: int(v) for k, v in bundle.subset_process["State of blast furnace"].value_counts().items()}
    return {
        "dataset_id": bundle.dataset_id,
        "metadata": bundle.metadata,
        "files": _hashes(bundle),
        "process": process,
        "labels": labels,
        "subset_process": subset_process,
        "subset_labels": subset_labels,
        "states": states,
        "subset_overlap": {"process_rows": len(overlap_process), "label_rows": len(overlap_labels), "equal_process_values": equal_process, "equal_label_values": equal_labels, "subset_is_exact_overlap": len(overlap_process) == len(bundle.subset_process) and len(overlap_labels) == len(bundle.subset_labels) and all(v == len(bundle.subset_process) for v in equal_process.values()) and equal_labels == len(bundle.subset_labels)},
        "checks": {"hourly_process": bool((bundle.process["dt"].diff().dropna() == pd.Timedelta(hours=1)).all()), "labels_strictly_chronological": bool(bundle.labels["dt"].is_monotonic_increasing), "label_release_time_available": False, "timezone_known": False},
    }


def audit_zju(bundle: DatasetBundle) -> dict[str, Any]:
    workbook = bundle.workbook
    csv = bundle.csv
    mapping = {"透气性指数": "Blast furnace permeability index", "理论燃烧温度": "Theoretical combustion temperature", "富氧压力": "Enriching oxygen pressure", "全压差": "Total pressure drop", "实际风速": "Actual blast velocity", "冷风温度": "Cold blast temperature", "热风温度": "Hot blast temperature", "顶温东北": "Top temperature", "鼓风湿度": "Blast humidity", "设定喷煤量": "Coal injection set value", "last": "Fomer SI", "SI": "SI"}
    equal = {left: int(np.isclose(csv[left], workbook[right], rtol=0, atol=1e-12).sum()) for left, right in mapping.items()}
    former_previous = int((workbook["Fomer SI"].iloc[1:].reset_index(drop=True) == workbook["SI"].shift(1).iloc[1:].reset_index(drop=True)).sum())
    return {
        "dataset_id": bundle.dataset_id,
        "metadata": bundle.metadata,
        "files": _hashes(bundle),
        "workbook": _frame_summary(workbook, "化验时间", "SI"),
        "csv": {"rows": len(csv), "columns": list(csv.columns), "missing": {k: int(v) for k, v in csv.isna().sum().items() if v}},
        "csv_matches_workbook": equal,
        "former_si": {"exact_previous_target_count": former_previous, "exact_current_target_count": int((workbook["Fomer SI"] == workbook["SI"]).sum()), "construction_known": False, "availability_known": False},
        "checks": {"time_unique": bool(workbook["化验时间"].is_unique), "time_chronological": bool(workbook["化验时间"].is_monotonic_increasing), "label_release_time_available": False, "timezone_known": False, "units_known": False},
    }


def audit_all(data_root: Path) -> dict[str, Any]:
    mendeley = load_mendeley(data_root)
    zju = load_zju(data_root)
    result = {"mendeley": audit_mendeley(mendeley), "zju": audit_zju(zju)}
    for dataset in result.values():
        for name, file_info in dataset["files"].items():
            if file_info["matches_expected"] is False:
                raise ValueError(f"SHA-256 mismatch for {dataset['dataset_id']}::{name}")
    return result
