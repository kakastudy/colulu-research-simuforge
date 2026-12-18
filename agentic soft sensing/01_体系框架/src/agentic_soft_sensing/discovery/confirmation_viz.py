"""Publication-style figures for held-out synthetic confirmation."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
import numpy as np

from .confirmation import METHODS, SCENARIOS
from .evolution_viz import C, _panel, _save, _style


COLORS = {"A9_fixed_PLS": C["grey"], "F0_raw_rank": C["gold"], "F1_residual": C["sky"], "F2_hybrid": C["purple"], "F3_feedback": C["blue"], "A8_fixed_rules": C["orange"]}
LABELS = {"A9_fixed_PLS": "A9 fixed PLS", "F0_raw_rank": "F0 raw rank", "F1_residual": "F1 residual", "F2_hybrid": "F2 hybrid", "F3_feedback": "F3 feedback", "A8_fixed_rules": "A8 fixed rules"}


def _summary_map(rows: list[dict[str, Any]], cohort: str) -> dict[tuple[str, str], dict[str, Any]]:
    return {(row["scenario"], row["method"]): row for row in rows if row["cohort"] == cohort}


def _feedback(result: dict[str, Any], output: Path, pdf: PdfPages, dpi: int) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.2)); fig.suptitle("Frozen feedback policy: held-out synthetic seed confirmation", fontsize=16, fontweight="bold", y=.985)
    summary = result["summary"]["feedback"]; maps = {cohort: _summary_map(summary, cohort) for cohort in ("reference", "confirmation")}
    methods = ("A9_fixed_PLS", "F0_raw_rank", "F3_feedback", "A8_fixed_rules")
    y_max = max([row["mean"] + (row["sd"] or 0) for row in summary if row["method"] in methods and row["mean"] is not None] + [1]) * 1.08
    for i, cohort in enumerate(("reference", "confirmation")):
        ax = axes[0, i]; pos = np.arange(len(SCENARIOS)); data = maps[cohort]
        for method in methods:
            vals = [data.get((scenario, method), {}) for scenario in SCENARIOS]
            ax.errorbar(pos, [row.get("mean", np.nan) for row in vals], yerr=[row.get("sd") or 0 for row in vals], fmt="o-", color=COLORS[method], ms=5, lw=1.2, capsize=3, label=LABELS[method])
        seeds = result["reference"]["seeds"] if cohort == "reference" else result["manifest"]["seeds"]
        ax.set(xticks=pos, xticklabels=[scenario.replace("_", "\n") for scenario in SCENARIOS], ylim=(0, y_max), ylabel="Test RMSE (synthetic units)", title=f"{cohort.title()}: mean ± SD across {len(seeds)} seeds")
        ax.grid(axis="y", color="#E5E7EB", lw=.6); ax.legend(frameon=False, ncol=2, loc="upper left", bbox_to_anchor=(.02, .98), fontsize=7); _panel(ax, "AB"[i])
    rows = result["feedback"]["rows"]
    for i, baseline in enumerate(("F0_raw_rank", "A8_fixed_rules")):
        ax = axes[1, i]; pos = np.arange(len(SCENARIOS))
        for j, scenario in enumerate(SCENARIOS):
            subset = [row for row in rows if row["scenario"] == scenario]
            values = [row["methods"]["F3_feedback"]["test"]["rmse"] - row["methods"][baseline]["test"]["rmse"] for row in subset]
            xs = j + np.linspace(-.12, .12, len(values))
            ax.scatter(xs, values, s=28, color=COLORS[baseline], edgecolors="white", linewidths=.4, zorder=3)
            if values: ax.plot([j-.18, j+.18], [np.mean(values)] * 2, color=C["black"], lw=1.2)
        ax.axhline(0, color="#64748B", ls="--", lw=1); ax.set(xticks=pos, xticklabels=[scenario.replace("_", "\n") for scenario in SCENARIOS], ylabel=f"ΔRMSE (F3 − {LABELS[baseline]})", title=f"Confirmation: paired seed deltas vs {LABELS[baseline]}"); ax.grid(axis="y", color="#E5E7EB", lw=.6); _panel(ax, "CD"[i])
    fig.text(.5, .025, "New seeds are disjoint from 101–103; seed dispersion is descriptive, not independent devices or field evidence. Negative controls are retained.", ha="center", fontsize=8.5, color=C["grey"]); fig.subplots_adjust(left=.09, right=.97, top=.84, bottom=.14, wspace=.28, hspace=.60); _save(fig, output, "fig01_feedback_confirmation", pdf, dpi)


def _runtime(result: dict[str, Any], output: Path, pdf: PdfPages, dpi: int) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.2)); fig.suptitle("Runtime confirmation: wrong updates and good-then-bad rollback", fontsize=16, fontweight="bold", y=.985)
    rows = result["summary"]["runtime"]; delays = sorted({row["label_delay_rows"] for row in rows}); x = np.arange(len(delays))
    for panel, scenario in enumerate(("wrong", "good_then_bad")):
        ax = axes[0, panel]
        for cohort, offset, style in (("reference", -.12, "--"), ("confirmation", .12, "-")):
            subset = [row for row in rows if row["cohort"] == cohort and row["scenario"] == scenario]
            for key, color, label in (("legacy_wrong_rows_mean", C["orange"], "Legacy gated"), ("shadow_wrong_rows_mean", C["blue"], "Shadow-first")):
                values = [next((row[key] for row in subset if row["label_delay_rows"] == delay), np.nan) for delay in delays]
                method_offset = (-.05 if key.startswith("legacy") else .05) if scenario == "good_then_bad" else 0
                ax.plot(x + offset + method_offset, values, marker="o" if cohort == "confirmation" else "s", color=color, ls=style, lw=1.2, ms=5, label=f"{label} ({cohort})")
        ax.set(xticks=x, xticklabels=[str(delay) for delay in delays], xlabel="Label delay (rows; 0 = next-row minimum)", ylabel="Wrong live rows", title="Wrong update: shadow rejection" if scenario == "wrong" else "Good candidate, then wrong revision")
        ax.grid(axis="y", color="#E5E7EB", lw=.6); ax.legend(frameon=False, ncol=2, fontsize=7); _panel(ax, "AB"[panel])
    ax = axes[1, 0]; confirmation = [row for row in rows if row["cohort"] == "confirmation"]
    for position, (scenario, key, color, label) in enumerate((("wrong", "rejected", C["blue"], "Wrong: rejected"), ("good_then_bad", "promoted", C["green"], "Good-then-bad: promoted"), ("good_then_bad", "rolled_back", C["purple"], "Good-then-bad: rolled back"))):
        values = [next((row[key] for row in confirmation if row["scenario"] == scenario and row["label_delay_rows"] == delay), 0) for delay in delays]
        ax.bar(x + (position-1)*.22, values, .18, color=color, label=label)
    ax.set(xticks=x, xticklabels=[str(delay) for delay in delays], xlabel="Label delay (rows)", ylabel="Runs", ylim=(0, len(result["manifest"]["seeds"]) + .5), title="Confirmation: gate paths across seeds"); ax.grid(axis="y", color="#E5E7EB", lw=.6); ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(.5,1.18), fontsize=6.5); _panel(ax, "C")
    ax = axes[1, 1]; ax.axis("off"); _panel(ax, "D"); ax.text(.02, .88, "Evidence boundary", fontsize=12, fontweight="bold", color=C["black"]); ax.text(.02, .70, f"Frozen policy: {result['manifest']['policy_revision']['id']}", fontsize=10); ax.text(.02, .56, f"New seeds: {', '.join(map(str, result['manifest']['seeds']))}", fontsize=10); ax.text(.02, .42, "No real data or outer labels accessed.", fontsize=10); ax.text(.02, .28, "Controlled injections only; not field safety.", fontsize=10); ax.text(.02, .14, "A previously good candidate can still expose a bad revision before causal rollback.", fontsize=9, color=C["grey"])
    fig.text(.5, .025, "Same frozen policy and runtime thresholds; original and confirmation seeds are disjoint. Wrong exposure is measured after the bad revision for good-then-bad.", ha="center", fontsize=8.5, color=C["grey"]); fig.subplots_adjust(left=.09, right=.97, top=.86, bottom=.14, wspace=.28, hspace=.58); _save(fig, output, "fig02_runtime_confirmation", pdf, dpi)


def render(result: dict[str, Any], output: Path) -> list[str]:
    output.mkdir(parents=True, exist_ok=True); _style(); dpi = int(load_dpi())
    names = []
    with PdfPages(output / "FIGURES.pdf") as pdf:
        _feedback(result, output, pdf, dpi); names.append("fig01_feedback_confirmation")
        _runtime(result, output, pdf, dpi); names.append("fig02_runtime_confirmation")
    cards = []
    for name in names:
        encoded = base64.b64encode((output / f"{name}.png").read_bytes()).decode()
        cards.append(f'<article><h2>{name}</h2><img src="data:image/png;base64,{encoded}" alt="{name}"><p><a href="{name}.svg">SVG</a> · <a href="{name}.pdf">PDF</a></p></article>')
    html = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>2.1 Confirmation Figures</title><style>body{font:15px system-ui;margin:0;background:#f3f5f7;color:#171717}main{max-width:1200px;margin:auto;padding:28px}h1{margin:0 0 8px}article{background:white;border:1px solid #e5e7eb;border-radius:12px;padding:18px;margin:18px 0}img{width:100%;height:auto}a{color:#0072b2}p{color:#667085}</style></head><body><main><h1>2.1 — Held-out Synthetic Confirmation</h1><p>Offline 300-dpi PNG plus editable SVG/PDF. No real data or outer labels accessed.</p>' + ''.join(cards) + '</main></body></html>'
    (output / "FIGURE_GALLERY.html").write_text(html, encoding="utf-8")
    return names


def load_dpi() -> int:
    from ..config import load_yaml
    return int(load_yaml("evolution.yaml")["evolution"].get("figures", {}).get("dpi", 300))
