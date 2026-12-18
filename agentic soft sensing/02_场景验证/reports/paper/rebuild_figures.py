#!/usr/bin/env python3
"""Rebuild revised paper figures 2–4 from saved evidence only (no experiments).

Run from the project root: python reports/paper/rebuild_figures.py
The 13-page figure collection and gallery are synchronized without rerendering
unrelated figures. The paper PDF can then be rebuilt with build_paper.py.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pymupdf
from matplotlib.backends.backend_pdf import PdfPages

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
AUDIT = ROOT / "reports" / "performance_audit"
FIGURES = AUDIT / "figures"
V2 = ROOT / "reports" / "agentic_v2"
sys.path.insert(0, str(ROOT / "src"))

from agentic_soft_sensing.agentic.visualization import (  # noqa: E402
    REVISED_CAPTIONS,
    _capability,
    _gallery,
    _missing_heat,
    _style,
    _transfer,
)


def _audit(data: dict) -> dict:
    e1 = data["e1"]
    rows = pd.DataFrame(e1["rows"])
    summary = pd.DataFrame(e1["summary"])
    metrics = data["metrics"]
    frame = metrics[metrics.experiment == "v2_missing"].pivot(index=["release_lag_minutes", "mechanism", "ratio"], columns="variant", values="rmse")
    hold = metrics[metrics.experiment == "v2_missing_holdout"].pivot(index=["release_lag_minutes", "mechanism", "ratio"], columns="variant", values="rmse")
    delta = frame.A0_optimized - frame.M2_knn
    hold_delta = hold.A0_optimized - hold.M2_knn
    missing_raw = data["missing_raw"]
    missing_hold = missing_raw[missing_raw.fold == 2]
    missing_ties = int(np.isclose(missing_hold.A0_optimized, missing_hold.M2_knn, rtol=0, atol=1e-12).sum())
    missing_rows = int(len(missing_hold))
    missing_runs = int(missing_hold[["release_lag_minutes", "mechanism", "ratio", "seed"]].drop_duplicates().shape[0])
    transfer = data["transfer"]
    transfer_hold = transfer[transfer.fold == 2]
    transfer_ties = int(np.isclose(transfer_hold.A0_optimized, transfer_hold.A3_direct, rtol=0, atol=1e-12).sum())
    transfer_rows = int(len(transfer_hold))
    transfer_runs = transfer_hold[["release_lag_minutes", "budget_fraction", "seed"]].drop_duplicates().shape[0]
    e1_counts = {row.method: int(row.exact_set_match * row.tasks) for row in summary.itertuples()}
    m3_failure = rows[(rows.method == "M3_semantic_unit_domain") & (rows.exact_set_match == 0)].task_id.tolist()
    if e1_counts != {"M1_name_category": 1, "M2_input_names": 5, "M3_semantic_unit_domain": 9, "M4_capability_agent": 10, "M5_capability_rules": 10}:
        raise ValueError(f"Unexpected E1 exact-match counts: {e1_counts}")
    if m3_failure != ["requires_uncertainty"]:
        raise ValueError(f"Unexpected M3 failure: {m3_failure}")
    if transfer_ties != transfer_rows or transfer_runs != 30:
        raise ValueError(f"Unexpected transfer fold-2 tie: {transfer_ties}/{transfer_rows}, runs={transfer_runs}")
    if not np.allclose(hold_delta, 0, atol=1e-12, rtol=0) or missing_ties != missing_rows or missing_runs != 120:
        raise ValueError(f"Missing fold-2 A0/KNN tie failed: {missing_ties}/{missing_rows}, runs={missing_runs}")
    if not (frame.M3_mice > frame.M2_knn).all():
        raise ValueError("MICE is not worse than KNN in every condition")
    return {
        "figure_2": {"e1_exact_match_counts": e1_counts, "m3_failed_tasks": m3_failure, "tasks": 10, "methods": 5},
        "figure_3": {"fold_2_paired_blocks_per_budget_lag": 16, "bootstrap_resamples": 1000, "fold_2_direct_tie_runs": transfer_runs, "fold_2_direct_tie_rows": transfer_ties, "fold_2_total_rows": transfer_rows, "budget_0_T0": "unavailable"},
        "figure_4": {
            "lag_0_exact_ties": int(np.isclose(delta.loc[0], 0, atol=1e-12, rtol=0).sum()),
            "lag_0_knn_rmse_min": float(frame.loc[0].M2_knn.min()),
            "lag_0_knn_rmse_max": float(frame.loc[0].M2_knn.max()),
            "lag_120_better": int((delta.loc[120] < -1e-12).sum()),
            "lag_120_ties": int(np.isclose(delta.loc[120], 0, atol=1e-12, rtol=0).sum()),
            "lag_120_worse": int((delta.loc[120] > 1e-12).sum()),
            "all_fold_better": int((delta < -1e-12).sum()),
            "all_fold_ties": int(np.isclose(delta, 0, atol=1e-12, rtol=0).sum()),
            "all_fold_worse": int((delta > 1e-12).sum()),
            "fold_2_exact_tie_conditions": int(np.isclose(hold_delta, 0, atol=1e-12, rtol=0).sum()),
            "fold_2_exact_ties": missing_runs,
            "fold_2_exact_tie_rows": missing_ties,
            "fold_2_total_rows": missing_rows,
            "mice_worse_than_knn": int((frame.M3_mice > frame.M2_knn).sum()),
        },
    }


def main() -> None:
    data = {
        "e1": json.loads((V2 / "e1" / "e1_results.json").read_text(encoding="utf-8")),
        "metrics": pd.read_csv(AUDIT / "performance_metrics.csv", low_memory=False),
        "holdout_statistics": pd.read_csv(AUDIT / "holdout_statistics.csv", low_memory=False).to_dict("records"),
        "transfer": pd.read_csv(V2 / "agentic_transfer_predictions.csv.gz", parse_dates=["target_time"]),
        "missing_raw": pd.read_csv(V2 / "agentic_missing_predictions.csv.gz", usecols=["release_lag_minutes", "fold", "mechanism", "ratio", "seed", "A0_optimized", "M2_knn"]),
    }
    audit = _audit(data)
    _style()
    with tempfile.TemporaryDirectory(prefix="paper-figures-") as temporary:
        with PdfPages(Path(temporary) / "revised.pdf") as pdf:
            _capability(data, FIGURES, pdf)
            _transfer(data, FIGURES, pdf)
            _missing_heat(data, FIGURES, pdf)

    index_path = FIGURES / "figure_index.csv"
    index = pd.read_csv(index_path)
    for key, caption in REVISED_CAPTIONS.items():
        index.loc[index.key == key, "caption"] = caption
    index.to_csv(index_path, index=False)
    _gallery(FIGURES, index.to_dict("records"))

    combined = pymupdf.open()
    for key in index.key:
        source = pymupdf.open(FIGURES / f"{key}.pdf")
        if len(source) != 1:
            raise ValueError(f"Expected one page for {key}")
        combined.insert_pdf(source)
        source.close()
    if len(combined) != 13:
        raise ValueError(f"Expected 13 figures, got {len(combined)}")
    combined.save(FIGURES / "FIGURES.pdf", garbage=4, deflate=True)
    combined.close()

    report = AUDIT / "PERFORMANCE_REPORT.md"
    text = report.read_text(encoding="utf-8")
    replacements = {
        "原稿 Figure 2：能力画像字段、匹配流程、E1 M1–M5 检索与不兼容拒绝。": REVISED_CAPTIONS["fig02_capability"],
        "原稿 Figure 3：v2 三折迁移；A0 与直传并列时明确重叠；折 2 与从头训练配对差及 95% 区间。": REVISED_CAPTIONS["fig03_transfer"],
        "原稿 Figure 4：v2 5 机制×4 比例；A0 与 MICE 相对 KNN 的 RMSE 差，分行独立色标。": REVISED_CAPTIONS["fig04_missing_heat"],
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    report.write_text(text, encoding="utf-8")
    (HERE / "figure_revision_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False, indent=2))
    print(f"Rebuilt figures 2–4 and synchronized {FIGURES / 'FIGURES.pdf'} (13 pages).")


if __name__ == "__main__":
    main()
