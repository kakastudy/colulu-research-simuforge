"""Publication-style, offline Matplotlib figures. English labels; Chinese captions in the report."""

import base64
import html
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

from .performance import MISSING_PRIMARY, TRANSFER_PRIMARY, _blocks, score


C = {"blue": "#0072B2", "orange": "#D55E00", "green": "#009E73", "purple": "#CC79A7", "gold": "#E69F00", "sky": "#56B4E9", "black": "#171717", "grey": "#6B7280", "light": "#E5E7EB"}
PALETTE = [C["blue"], C["orange"], C["green"], C["purple"], C["gold"], C["sky"], C["black"]]

REVISED_CAPTIONS = {
    "fig02_capability": "原稿 Figure 2：能力画像与契约流程、10 任务×5 方法精确集合矩阵及三项指标点图。",
    "fig03_transfer": "原稿 Figure 3：v2 折 2 的 16 个 7 天块配对箱型图、1,000 次 bootstrap 95% 区间及 5% 预算折间/三折 pooled RMSE。",
    "fig04_missing_heat": "原稿 Figure 4：5 机制×4 比例的绝对 RMSE、A0−KNN 有符号差及并列计数；0 分钟 20/20 并列，折 2 120/120 并列。",
}


def _style():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10, "legend.fontsize": 8, "xtick.labelsize": 8, "ytick.labelsize": 8, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9CA3AF", "axes.labelcolor": C["black"], "xtick.color": "#374151", "ytick.color": "#374151", "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white", "pdf.fonttype": 42, "svg.fonttype": "none", "axes.grid": False})


def _panel(ax, label):
    ax.text(-0.08, 1.04, label, transform=ax.transAxes, fontsize=13, fontweight="bold", va="bottom", ha="left", color=C["black"])


def _legend(ax, loc="best", ncol=1):
    ax.legend(loc=loc, frameon=False, ncol=ncol, handlelength=2.2, columnspacing=1.2)


def _core_inset(ax, frame, column):
    inset = ax.inset_axes([.60,.10,.35,.35])
    inset.scatter(frame.y_true, frame[column], s=3, alpha=.25, color=C["blue"], edgecolors="none")
    inset.plot([.2,.8],[.2,.8],"--",color=C["orange"],lw=.8)
    inset.set(xlim=(.2,.8),ylim=(.2,.8),xticks=[.2,.5,.8],yticks=[.2,.5,.8]); inset.tick_params(labelsize=6); inset.set_title("Core 0.2–0.8",fontsize=6)
    for spine in inset.spines.values(): spine.set_color("#CBD5E1"); spine.set_linewidth(.6)


def _save(fig, output: Path, key: str, pdf: PdfPages):
    for ext in ("png", "svg", "pdf"):
        fig.savefig(output / f"{key}.{ext}", dpi=300 if ext == "png" else None, bbox_inches="tight", pad_inches=.12)
    pdf.savefig(fig, bbox_inches="tight", pad_inches=.12)
    plt.close(fig)


def _framework(output, pdf):
    fig, ax = plt.subplots(figsize=(13.5, 6.2)); ax.set_xlim(0, 15); ax.set_ylim(0, 7); ax.axis("off")
    fig.suptitle("Agentic Soft Sensing: verifiable closed-loop framework", x=.5, y=.98, fontsize=17, fontweight="bold")
    boxes = [(0.25, 4.0, 2.5, 2.2, "A  Observation", ["Mendeley / single asset", "Sensors + released Si", "60-min horizon", "Lag: 0/120 min (assumed)"], C["blue"]), (3.15, 4.0, 2.5, 2.2, "B  Assets", ["Model / operator registry", "Capability + unit contracts", "Feature dependencies", "Versioned evidence"], C["green"]), (6.05, 4.0, 2.5, 2.2, "C  Orchestration", ["Understand / diagnose", "Transfer / adapt", "Evaluate / lifecycle", "Tools + LLM proposal"], C["purple"]), (8.95, 4.0, 2.5, 2.2, "D  Verification", ["Independent admission", "Risk + runtime evidence", "Shadow / monitor", "Rollback to stable"], C["orange"]), (11.85, 4.0, 2.8, 2.2, "E  Outputs", ["Observed vs predicted", "Interval + availability", "Version / audit trace", "Feedback to assets"], C["sky"])]
    for x, y, w, h, title, lines, color in boxes:
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=.08,rounding_size=.12",facecolor="#F8FAFC",edgecolor=color,linewidth=1.8))
        ax.text(x+.14,y+h-.28,title,color=color,fontweight="bold",fontsize=11)
        for i,line in enumerate(lines): ax.text(x+.14,y+h-.62-i*.34,line,fontsize=9,color=C["black"])
    for (x,y,w,h,*_) in boxes[:-1]:
        ax.add_patch(FancyArrowPatch((x+w+.05,y+h/2),(x+w+.35,y+h/2),arrowstyle="-|>",mutation_scale=15,color="#64748B",lw=1.5))
    for x in (.55,1.05,1.55): ax.scatter([x],[4.18],s=45,color=C["blue"],edgecolors="white",linewidths=.6); ax.plot([x,x],[4.18,4.35],color=C["blue"],lw=.8)
    for row in range(3):
        for col in range(4): ax.add_patch(Rectangle((3.42+col*.22,4.08+row*.10),.17,.07,facecolor=C["green"] if (row+col)%3 else C["light"],edgecolor="none"))
    for x,color in ((9.3,C["green"]),(9.65,C["gold"]),(10.0,C["orange"])): ax.scatter([x],[4.18],s=55,color=color,edgecolors="white",linewidths=.6)
    ax.plot([12.1,12.4,12.7,13.0,13.3,13.6,13.9,14.2],[4.17,4.26,4.20,4.34,4.24,4.30,4.19,4.25],color=C["black"],lw=1)
    ax.plot([12.1,12.4,12.7,13.0,13.3,13.6,13.9,14.2],[4.18,4.23,4.21,4.30,4.23,4.28,4.20,4.24],color=C["blue"],lw=1,ls="--")
    ax.text(13.1,4.02,"schematic",ha="center",fontsize=6,color=C["grey"])
    ax.add_patch(FancyArrowPatch((13.3,3.9),(13.3,2.65),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5))
    ax.add_patch(FancyArrowPatch((13.3,2.65),(4.4,2.65),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5))
    ax.add_patch(FancyArrowPatch((4.4,2.65),(4.4,3.9),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5))
    ax.text(8.75,2.85,"Feedback / knowledge update",ha="center",fontsize=10,color=C["grey"])
    ax.add_patch(Rectangle((.25,.35),14.4,1.65,facecolor="#F8FAFC",edgecolor="#CBD5E1",lw=1))
    ax.text(.45,1.67,"Evidence boundary",fontweight="bold",fontsize=10,color=C["black"])
    ax.text(.45,1.18,"Historical E1-E6 and P3 are separate from v2 focused/replay; controlled interventions are not observed industrial faults.",fontsize=9)
    ax.text(.45,.75,"Cross-device/process: blocked until ZJU units, feature mapping, timestamps, release protocol and horizon are verified.",fontsize=9)
    _save(fig, output, "fig01_framework", pdf)


def _baseline(data, output, pdf):
    fig, axes = plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Baseline: observed versus predicted Si", fontsize=16, fontweight="bold", y=.98)
    baseline = data["baseline"]
    for i, lag in enumerate((0,120)):
        ax = axes[0,i]; frame = baseline[(baseline.release_lag_minutes == lag) & (baseline.model_id == "ridge")]
        ax.hexbin(frame.y_true, frame.y_pred, gridsize=42, mincnt=1, cmap="Blues", linewidths=0)
        ax.set(xlim=(-.6,3.2),ylim=(-.6,3.2),xlabel="Observed Si (%)",ylabel="Predicted Si (%)",title=f"{lag}-min label lag | Ridge")
        ax.plot([-.6,3.2],[-.6,3.2],"--",color=C["orange"],lw=1.3,label="Identity")
        metric = score(frame.y_true, frame.y_pred); ax.text(.04,.95,f"n={metric['n']}  RMSE={metric['rmse']:.3f}\nMAE={metric['mae']:.3f}  R²={metric['r2']:.3f}",transform=ax.transAxes,va="top",fontsize=8,bbox={"facecolor":"white","alpha":.85,"edgecolor":"none"}); _core_inset(ax,frame,"y_pred")
        _panel(ax,"AB"[i])
        ax = axes[1,i]; frame = baseline[(baseline.release_lag_minutes == lag) & baseline.model_id.isin(["ridge","persistence"])].pivot(index="target_time",columns="model_id",values="y_pred").sort_index().iloc[:180]
        truth = baseline[(baseline.release_lag_minutes == lag) & (baseline.model_id == "ridge")].sort_values("target_time").iloc[:180]
        ax.plot(truth.target_time,truth.y_true,color=C["black"],lw=1.2,label="Observed")
        ax.plot(frame.index,frame.ridge,color=C["blue"],lw=1.1,label="Ridge")
        ax.plot(frame.index,frame.persistence,color=C["orange"],lw=.9,ls="--",label="Persistence")
        ax.set(xlabel="Target time",ylabel="Si (%)",title=f"First 180 test targets | {lag}-min lag")
        ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=3); _panel(ax,"CD"[i])
    fig.text(.5,.015,"Raw Phase 1 outputs; negative Ridge predictions at 120 min are shown, not silently clipped. Test rows are not independent samples.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig08_baseline",pdf)


def _transfer(data, output, pdf):
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.3))
    fig.suptitle("Transfer: held-out block variability and direct fallback", fontsize=16, fontweight="bold", y=.985)
    metrics = data["metrics"]
    stats = pd.DataFrame(data["holdout_statistics"])
    transfer = data["transfer"]
    budgets = [0, .01, .05, .10, .20]
    positions = np.arange(len(budgets))
    box_color = C["blue"]
    for i, lag in enumerate((0, 120)):
        ax = axes[0, i]
        samples = []
        effects = []
        for budget in budgets[1:]:
            frame = transfer[(transfer.release_lag_minutes == lag) & (transfer.fold == 2) & (transfer.budget_fraction == budget)]
            items = _blocks(frame, "A0_optimized", "T0_from_scratch")
            if 2 not in items or len(items[2]) != 16:
                raise ValueError(f"Expected 16 paired 7-day blocks for lag={lag}, budget={budget}")
            samples.append([np.sqrt(sse_a / n) - np.sqrt(sse_b / n) for n, sse_a, sse_b in items[2]])
            row = stats[(stats.component == "transfer") & (stats.release_lag_minutes == lag) & (stats.baseline == "T0_from_scratch") & (stats.budget_fraction == budget)]
            if len(row) != 1:
                raise ValueError(f"Expected one holdout statistic for lag={lag}, budget={budget}")
            effects.append(row.iloc[0])
        ax.axhline(0, color="#64748B", lw=1, ls="--", zorder=1)
        ax.axhspan(-1.4, 0, color="#F1F7FA", zorder=0)
        bp = ax.boxplot(samples, positions=positions[1:], widths=.47, patch_artist=True, showfliers=False,
                        boxprops={"facecolor": "#DCEEF6", "edgecolor": box_color, "linewidth": 1.2},
                        medianprops={"color": box_color, "linewidth": 1.6},
                        whiskerprops={"color": box_color, "linewidth": 1.0},
                        capprops={"color": box_color, "linewidth": 1.0})
        for j, values in enumerate(samples, 1):
            # A fixed deterministic offset displays each block without suggesting independence.
            jitter = np.linspace(-.15, .15, len(values))
            ax.scatter(j + jitter, values, s=13, color="#526778", alpha=.75, edgecolors="white", linewidths=.35, zorder=3)
            row = effects[j - 1]
            ax.errorbar(j, row.delta_rmse, yerr=[[row.delta_rmse - row.ci_low], [row.ci_high - row.delta_rmse]],
                        fmt="D", color=C["orange"], ms=5, lw=1.4, capsize=4, zorder=5)
        ax.text(0, -.16, "N/A", ha="center", va="center", fontsize=9, fontweight="bold", color=C["grey"])
        ax.text(0, -.30, "T0 not fitted", ha="center", va="center", fontsize=7, color=C["grey"])
        ax.set(xlim=(-.42, 4.42), ylim=(-1.4, .13), xticks=positions, xticklabels=["0%", "1%", "5%", "10%", "20%"],
               xlabel="Target-label budget (categorical)", ylabel="ΔRMSE (A0 − T0; Si percentage points)",
               title=f"{lag}-min lag | fold 2: 16 paired 7-day blocks")
        ax.set_yticks([0.0, -.4, -.8, -1.2])
        ax.grid(axis="y", color="#E5E7EB", lw=.6, zorder=0)
        ax.tick_params(axis="x", labelsize=9)
        _panel(ax, "AB"[i])

        ax = axes[1, i]
        frame = transfer[(transfer.release_lag_minutes == lag) & (transfer.budget_fraction == .05)]
        values = []
        for fold in (0, 1, 2):
            group = frame[frame.fold == fold]
            a0 = score(group.y_true, group.A0_optimized)["rmse"]
            direct = score(group.y_true, group.A3_direct)["rmse"]
            scratch = score(group.y_true, group.T0_from_scratch)["rmse"]
            if not np.isclose(a0, direct, rtol=0, atol=1e-12):
                raise ValueError(f"A0 and direct are not equal for lag={lag}, fold={fold}")
            values.append((f"Fold {fold}", a0, scratch, False))
        pooled = metrics[(metrics.experiment == "v2_transfer") & (metrics.release_lag_minutes == lag) & (metrics.budget_fraction == .05)]
        a0 = float(pooled[pooled.variant == "A0_optimized"].rmse.iloc[0])
        direct = float(pooled[pooled.variant == "A3_direct"].rmse.iloc[0])
        scratch = float(pooled[pooled.variant == "T0_from_scratch"].rmse.iloc[0])
        if not np.isclose(a0, direct, rtol=0, atol=1e-12):
            raise ValueError(f"Pooled A0 and direct differ for lag={lag}")
        values.append(("Pooled", a0, scratch, True))
        for y, (name, a0, scratch, pooled_row) in enumerate(values):
            ax.plot([a0, scratch], [y, y], color="#CBD5E1", lw=1.1, zorder=1)
            ax.scatter([a0], [y], s=62 if pooled_row else 48, marker="D" if pooled_row else "o", facecolors="white", edgecolors=C["black"], linewidths=1.2, zorder=3)
            ax.scatter([a0], [y], s=17 if pooled_row else 13, marker="D" if pooled_row else "o", color=C["blue"], edgecolors="none", zorder=4)
            ax.scatter([scratch], [y], s=62 if pooled_row else 48, marker="D" if pooled_row else "s", color=C["orange"], edgecolors="white", linewidths=.6, zorder=3)
            ax.text(scratch + .02, y, f"{scratch:.3f}", va="center", fontsize=9, color=C["orange"])
            if y == 0:
                ax.text(a0 - .025, y, f"{a0:.3f}", va="center", ha="right", fontsize=9, color=C["blue"])
        ax.axhline(2.5, color="#CBD5E1", lw=.8, ls=":")
        ax.set(xlim=(0, .78), ylim=(3.35, -.35), yticks=range(4), yticklabels=[x[0] for x in values],
               xlabel="RMSE (Si percentage points)", title=f"{lag}-min lag | 5% budget: folds and pooled")
        ax.set_xticks([0, .2, .4, .6])
        ax.grid(axis="x", color="#E5E7EB", lw=.6, zorder=0)
        _panel(ax, "CD"[i])
    handles = [Line2D([0], [0], marker="o", color="#526778", markersize=4, linestyle="none", label="7-day paired block"),
               Line2D([0], [0], color=C["blue"], lw=6, alpha=.3, label="Box: median / IQR"),
               Line2D([0], [0], marker="D", color=C["orange"], markersize=5, label="Fold-2 pooled Δ + 95% CI"),
               Line2D([0], [0], marker="o", color=C["blue"], markersize=5, linestyle="none", label="A0 = T1 direct"),
               Line2D([0], [0], marker="s", color=C["orange"], markersize=5, linestyle="none", label="T0 scratch")]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(.5, .94), ncol=5, frameon=False, fontsize=8.5, handlelength=1.5, columnspacing=1.2)
    fig.text(.5, .035, "A/B: 16 blocks per budget in fold 2; boxes show spread, diamonds show pooled paired Δ and 95% CI (1,000 resamples).", ha="center", fontsize=8.5, color=C["grey"])
    fig.text(.5, .012, "C/D: 5% budget, fold-level pooled RMSE; A0=T1 in 30/30 fold-2 runs. Seeds are repetitions, not independent devices.", ha="center", fontsize=8.5, color=C["grey"])
    fig.subplots_adjust(left=.09, right=.97, top=.87, bottom=.13, wspace=.27, hspace=.56)
    _save(fig, output, "fig03_transfer", pdf)


def _missing_position(mechanism: str, ratio: float) -> float:
    mechanisms = ["mcar", "continuous", "structural", "importance", "joint"]
    ratios = [.1, .2, .3, .5]
    return mechanisms.index(mechanism) * 5 + ratios.index(ratio)


def _missing_ticks(ax):
    mechanisms = ["MCAR", "Continuous", "Structural", "Importance", "Joint"]
    ratios = ["10", "20", "30", "50"]
    centers = [i * 5 + 1.5 for i in range(5)]
    for x in [3.5, 8.5, 13.5, 18.5]:
        ax.axvline(x, color="#E5E7EB", lw=.8, zorder=0)
    ax.set_xticks([])
    for x, name in zip(centers, mechanisms):
        ax.text(x, -.20, name, transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=8.5, color=C["black"])
    for group in range(5):
        for j, ratio in enumerate(ratios):
            ax.text(group * 5 + j, -.055, ratio, transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=8.5, color=C["grey"])
    ax.set_xlim(-.6, 23.6)


def _missing_heat(data, output, pdf):
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.3))
    fig.suptitle("Missingness: absolute RMSE, exact ties and signed differences", fontsize=16, fontweight="bold", y=.985)
    metrics = data["metrics"]
    frame = metrics[metrics.experiment == "v2_missing"]
    values = frame.pivot(index=["release_lag_minutes", "mechanism", "ratio"], columns="variant", values="rmse")
    if len(values) != 40:
        raise ValueError(f"Expected 40 missingness conditions, got {len(values)}")
    for i, lag in enumerate((0, 120)):
        ax = axes[0, i]
        subset = values.loc[lag].reset_index()
        for _, row in subset.iterrows():
            x = _missing_position(row.mechanism, row.ratio)
            knn = float(row.M2_knn); a0 = float(row.A0_optimized); mice = float(row.M3_mice)
            ax.plot([x, x], [knn, mice], color="#F1C5AA", lw=1.0, zorder=1)
            ax.scatter([x], [knn], s=42, marker="o", facecolors="white", edgecolors=C["black"], linewidths=1.0, zorder=3)
            ax.scatter([x], [a0], s=15, marker="o", color=C["blue"], edgecolors="none", zorder=4)
            ax.scatter([x], [mice], s=28, marker="D", color=C["orange"], edgecolors="white", linewidths=.4, zorder=3)
        ax.set(ylim=(.10, .155), yticks=[.10, .11, .12, .13, .14, .15], ylabel="Pooled RMSE (Si percentage points)",
               title=f"{lag}-min lag | A0 / KNN / MICE")
        ax.set_yticklabels(["0.10", "0.11", "0.12", "0.13", "0.14", "0.15"])
        ax.grid(axis="y", color="#E5E7EB", lw=.6, zorder=0)
        _missing_ticks(ax)
        if lag == 0:
            if not np.allclose(subset.A0_optimized, subset.M2_knn, rtol=0, atol=1e-12):
                raise ValueError("0-min A0 and KNN are not exact ties")
            ax.text(.02, .96, "20/20 exact ties: A0 = KNN\nKNN RMSE 0.1062–0.1132", transform=ax.transAxes, va="top", fontsize=8.5, fontweight="bold", color=C["blue"],
                    bbox={"facecolor": "white", "edgecolor": "#D9E3E8", "boxstyle": "round,pad=.18", "alpha": .95})
        else:
            ax.text(.02, .96, "A0 differences are tiny; see C", transform=ax.transAxes, va="top", fontsize=8.5, color=C["grey"],
                    bbox={"facecolor": "white", "edgecolor": "#D9E3E8", "boxstyle": "round,pad=.18", "alpha": .95})
        _panel(ax, "AB"[i])

    ax = axes[1, 0]
    subset = values.loc[120].reset_index()
    ax.axhline(0, color="#64748B", lw=1, ls="--", zorder=1)
    for _, row in subset.iterrows():
        x = _missing_position(row.mechanism, row.ratio)
        delta = float(row.A0_optimized - row.M2_knn) * 1000
        tied = abs(delta) <= 1e-9
        color = C["grey"] if tied else (C["blue"] if delta < 0 else C["orange"])
        if not tied:
            ax.vlines(x, 0, delta, color=color, lw=1.1, alpha=.7, zorder=2)
        ax.scatter([x], [delta], s=30 if not tied else 24, marker="o" if not tied else "o", facecolors="white" if tied else color,
                   edgecolors=color, linewidths=.9, zorder=3)
        if row.mechanism == "importance" and row.ratio == .1:
            ax.annotate("−2.954*", (x, delta), xytext=(x + .4, delta - .28), fontsize=8.5, color=C["blue"], ha="left")
        if row.mechanism == "mcar" and row.ratio == .2:
            ax.annotate("−0.163*", (x, delta), xytext=(x + .35, delta - .40), fontsize=8.5, color=C["blue"], ha="left")
        if row.mechanism == "joint" and row.ratio == .2:
            ax.annotate("+0.018", (x, delta), xytext=(x + .15, delta + .35), fontsize=8.5, color=C["orange"], ha="left")
    ax.set(ylim=(-3.6, .65), yticks=[-3, -2, -1, 0], ylabel="ΔRMSE × 10³ (A0 − KNN)", title="120-min lag | signed differences; 10/20 ties")
    ax.grid(axis="y", color="#E5E7EB", lw=.6, zorder=0)
    _missing_ticks(ax); _panel(ax, "C")

    ax = axes[1, 1]; ax.axis("off"); _panel(ax, "D")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.text(.02, .95, "Outcome tally across 40 conditions", fontsize=11, fontweight="bold", va="top", color=C["black"])
    ax.text(.02, .83, "Blue = better · orange = worse · hollow = tie", fontsize=8.5, color=C["grey"], va="top")
    for row_i, lag in enumerate((0, 120)):
        y = .68 if row_i == 0 else .43
        ax.text(.02, y, f"{lag}-min", fontsize=9, va="center", color=C["black"])
        subset = values.loc[lag].reset_index()
        for _, row in subset.iterrows():
            x = .20 + _missing_position(row.mechanism, row.ratio) * .032
            delta = float(row.A0_optimized - row.M2_knn)
            state = "tie" if abs(delta) <= 1e-12 else ("better" if delta < 0 else "worse")
            color = {"tie": "#CBD5E1", "better": C["blue"], "worse": C["orange"]}[state]
            ax.scatter([x], [y], s=43, marker="o" if state == "tie" else ("^" if state == "better" else "v"), facecolors="white" if state == "tie" else color, edgecolors=color, linewidths=.8)
    ax.text(.02, .22, "All folds: 8 better / 30 ties / 2 worse", fontsize=9, fontweight="bold", color=C["black"])
    ax.text(.02, .09, "Fold 2 holdout: 120/120 exact ties", fontsize=9, fontweight="bold", color=C["blue"])
    ax.text(.02, -.035, "MICE is worse than KNN in 40/40 conditions; it is not an A0 action.", fontsize=8.5, color=C["grey"])
    handles = [Line2D([0], [0], marker="o", markerfacecolor="white", markeredgecolor=C["black"], markersize=6, linestyle="none", label="KNN (hollow)"),
               Line2D([0], [0], marker="o", color=C["blue"], markersize=4, linestyle="none", label="A0 (filled)"),
               Line2D([0], [0], marker="D", color=C["orange"], markersize=5, linestyle="none", label="MICE"),
               Line2D([0], [0], marker="o", markerfacecolor="white", markeredgecolor="#94A3B8", markersize=5, linestyle="none", label="Exact tie")]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(.5, .94), ncol=4, frameon=False, fontsize=8.5, handlelength=1.4, columnspacing=1.6)
    fig.text(.5, .045, "A/B: absolute pooled RMSE; 0-min A0=KNN in 20/20 conditions (zero difference, not zero RMSE). Ratios are 10/20/30/50%.", ha="center", fontsize=8.5, color=C["grey"])
    fig.text(.5, .020, "C: * Holm p<.05 across all folds only (MCAR 20%, p=.015984; importance 10%, p=.007992). D: fold 2 is independent holdout, not cross-device.", ha="center", fontsize=8.5, color=C["grey"])
    fig.subplots_adjust(left=.09, right=.97, top=.87, bottom=.15, wspace=.27, hspace=.72)
    _save(fig, output, "fig04_missing_heat", pdf)


def _missing_predictions(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Missingness: observed versus predicted Si (MCAR 30%, fold 2)",fontsize=16,fontweight="bold",y=.98)
    raw=data["missing"]
    for i,lag in enumerate((0,120)):
        frame=raw[(raw.release_lag_minutes==lag)&(raw.fold==2)&(raw.mechanism=="mcar")&(raw.ratio==.3)&(raw.seed==42)].sort_values("target_time")
        ax=axes[0,i]; show=frame.iloc[:180]
        ax.plot(show.target_time,show.y_true,color=C["black"],lw=1.1,label="Observed")
        for variant,label,color,ls in (("A0_optimized","A0 optimized",C["blue"],"-"),("M2_knn","KNN",C["orange"],"--"),("M3_mice","MICE",C["green"],":"),("M1_median","Median",C["purple"],"-.")):
            ax.plot(show.target_time,show[variant],color=color,lw=1,ls=ls,label=label)
        ax.set(xlabel="Target time",ylabel="Si (%)",title=f"First 180 held-out targets | {lag}-min lag"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"AB"[i])
        ax=axes[1,i]; ax.scatter(frame.y_true,frame.A0_optimized,s=7,alpha=.28,color=C["blue"],edgecolors="none"); ax.plot([0,3.2],[0,3.2],"--",color=C["orange"],lw=1.2)
        metric=score(frame.y_true,frame.A0_optimized); ax.set(xlim=(0,3.2),ylim=(0,3.2),xlabel="Observed Si (%)",ylabel="A0 predicted Si (%)",title=f"Parity | {lag}-min lag"); ax.text(.04,.95,f"n={metric['n']}  RMSE={metric['rmse']:.3f}\nMAE={metric['mae']:.3f}  R²={metric['r2']:.3f}",transform=ax.transAxes,va="top",fontsize=8,bbox={"facecolor":"white","alpha":.85,"edgecolor":"none"}); _core_inset(ax,frame,"A0_optimized"); _panel(ax,"CD"[i])
    fig.text(.5,.015,"Representative held-out scenario; all 5 mechanisms and 4 ratios are retained in the heatmap and raw prediction export.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig09_missing_predictions",pdf)


def _diagnosis(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Intelligence: controlled diagnosis and uncertainty",fontsize=16,fontweight="bold",y=.98)
    e4=data["e4"]; diag=pd.DataFrame(e4["diagnosis_summary"]); diag=diag[diag.split=="test"]
    for i,lag in enumerate((0,120)):
        ax=axes[0,i]; rows=diag[diag.release_lag_minutes==lag]; x=np.arange(len(rows)); ax.bar(x,rows.f1_mean,yerr=rows.f1_std,capsize=3,color=PALETTE[:len(rows)]); ax.set_xticks(x,[r.split("_")[0] for r in rows.method]); ax.set(ylabel="Anomaly F1 ± SD",title=f"{lag}-min lag | D0-D3",ylim=(0,1)); _panel(ax,"AB"[i])
    ax=axes[1,0]; raw=data["e4_raw"]; frame=raw[(raw.release_lag_minutes==0)&(raw.split=="test")&(raw.seed==42)].copy(); truth=frame.truth.to_numpy(); pred=frame.D3_agent_verified.to_numpy(); x=np.arange(len(frame)); ax.scatter(x[truth!="normal"],np.ones((truth!="normal").sum()),s=8,color=C["black"],label="Truth: anomaly",marker="|"); ax.scatter(x[pred!="normal"],np.zeros((pred!="normal").sum()),s=8,color=C["blue"],label="D3: anomaly",marker="|"); ax.set(yticks=[0,1],yticklabels=["D3","Truth"],xlabel="Test row",ylabel="",title="0-min lag | controlled event timeline"); _legend(ax,ncol=2); _panel(ax,"C")
    ax=axes[1,1]; unc=pd.DataFrame(e4["uncertainty_summary"]); unc=unc[(unc.split=="test")&unc.method.isin(["U1_global","U2_state","U3_ensemble"])]
    for j,scenario in enumerate(("clean","stress")):
        rows=unc[(unc.release_lag_minutes==0)&(unc.scenario==scenario)]; ax.plot(np.arange(len(rows)),rows.coverage_mean,marker="o",color=PALETTE[j],label=scenario)
    ax.axhline(.90,color=C["grey"],ls="--",lw=1,label="Nominal 90%"); ax.set_xticks([0,1,2],["U1","U2","U3"]); ax.set(ylabel="Interval coverage",xlabel="Method",title="0-min lag | coverage",ylim=(.7,1)); _legend(ax); _panel(ax,"D")
    fig.text(.5,.015,"D3 is deterministic. Controlled event truth is not observed industrial fault truth; stress coverage remains below the 90% target.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig05_diagnosis",pdf)


def _lifecycle(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Lifecycle: historical E5 and v2 controlled rollback",fontsize=16,fontweight="bold",y=.98)
    e5=pd.DataFrame(data["e5"]["summary"]); strategies=["S0_static","S1_periodic","S2_rule","S3_online","S4_shadow","S5_gated"]
    for i,lag in enumerate((0,120)):
        ax=axes[0,i]; rows=e5[(e5.release_lag_minutes==lag)&(e5.scenario=="stress")].set_index("strategy").reindex(strategies); x=np.arange(len(rows)); ax.bar(x,rows.test_rmse_mean,yerr=rows.test_rmse_std,capsize=3,color=PALETTE[:len(rows)]); ax.set_xticks(x,[s.split("_")[0] for s in strategies]); ax.set(ylabel="RMSE ± SD (%)",title=f"E5 stress | {lag}-min lag"); _panel(ax,"AB"[i])
        ax=axes[1,i]; frame=data["replay"][(data["replay"].release_lag_minutes==lag)&(data["replay"].scenario=="controlled_recoverable_shift")&(data["replay"].seed==42)].sort_values("target_time"); show=frame.iloc[:350]
        ax.plot(show.target_time,show.y_true,color=C["black"],lw=1,label="Observed"); ax.plot(show.target_time,show.stable_prediction,color=C["green"],lw=1,ls="--",label="Stable"); ax.plot(show.target_time,show.final_prediction,color=C["blue"],lw=1.1,label="Final")
        if "candidate_prediction" in show: ax.plot(show.target_time,show.candidate_prediction,color=C["orange"],lw=.9,ls=":",label="Candidate (counterfactual)")
        if "interval_lower" in show: ax.fill_between(show.target_time,show.interval_lower,show.interval_upper,color=C["blue"],alpha=.12,label="90% interval")
        row=next((r for r in data["replay_json"]["rows"] if r["release_lag_minutes"]==lag and r["scenario"]=="controlled_recoverable_shift" and r["seed"]==42),None)
        if row and row.get("monitor",{}).get("rollback_origin"):
            origin=pd.Timestamp(row["monitor"]["rollback_origin"]); ax.axvline(origin+pd.Timedelta(minutes=60),color=C["purple"],ls="--",lw=1.2,label="Rollback")
        ax.set(xlabel="Target time",ylabel="Si (%)",title=f"V2 recoverable shift | {lag}-min lag"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"CD"[i])
    fig.text(.5,.015,"Rollback is causal and occurs from the trigger chunk onward; candidate curves are counterfactual after rollback, not deployed outputs.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig06_lifecycle",pdf)


def _ablation(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Ablation: mechanism evidence and strong baselines",fontsize=16,fontweight="bold",y=.98)
    synthetic=pd.DataFrame(data["synthetic"]["summary"]); syn=synthetic[synthetic.split=="holdout"].set_index("variant")
    variants=["A0_full","A1_no_capability","A2_no_feature_knowledge","A3_no_transfer_agent","A4_no_adaptation_agent","A5_no_gate","A6_no_uncertainty","A7_no_rollback","A8_rules","A9_planning_only"]
    for i,(field,title) in enumerate((("task_success_rate","Task success"),("unsafe_action_rate","Unsafe action"))):
        ax=axes[0,i]; rows=syn.reindex(variants); x=np.arange(len(rows)); values=rows[field].fillna(0); ax.bar(x,values,color=[C["blue"] if v.startswith("A0") else C["orange"] if v in ("A5_no_gate","A7_no_rollback") else C["grey"] for v in variants]); ax.set_xticks(x,[v.split("_")[0] for v in variants]); ax.set(ylabel=title,title=title+" | synthetic holdout",ylim=(0,1)); ax.yaxis.set_major_formatter(PercentFormatter(1)); ax.text(9,.06,"N/A" if pd.isna(rows.iloc[9][field]) else "",ha="center",fontsize=8,color=C["black"]); _panel(ax,"AB"[i])
    ax=axes[1,0]; e6=pd.DataFrame(data["e6"]["lifecycle_summary"]); subset=e6[e6.variant.isin(["A0_full","A5_no_gate","A7_no_rollback","A8_rules","S0_static","S3_online","S4_shadow"])]
    for j,lag in enumerate((0,120)):
        rows=subset[(subset.release_lag_minutes==lag)&(subset.scenario=="stress")].set_index("variant").reindex(["A0_full","A5_no_gate","A7_no_rollback","A8_rules","S0_static","S3_online","S4_shadow"]); ax.plot(np.arange(len(rows)),rows.rmse_mean,marker="o",color=PALETTE[j],label=f"{lag}-min lag")
    ax.set_xticks(range(7),["A0","A5","A7","A8","S0","S3","S4"]); ax.set(ylabel="RMSE (%)",title="Historical E6 lifecycle | stress"); _legend(ax); _panel(ax,"C")
    ax=axes[1,1]; cost=e6[(e6.scenario=="stress")&e6.variant.isin(["A0_full","A8_rules","S0_static","S3_online","S4_shadow"])]
    for j,lag in enumerate((0,120)):
        rows=cost[cost.release_lag_minutes==lag].set_index("variant").reindex(["A0_full","A8_rules","S0_static","S3_online","S4_shadow"]); ax.bar(np.arange(len(rows))+(j-.5)*.35,rows.operator_elapsed_seconds_mean,width=.35,color=PALETTE[j],label=f"{lag}-min lag")
    ax.set_xticks(range(5),["A0","A8","S0","S3","S4"]); ax.set(ylabel="Operator elapsed (s)",title="Historical E6 stress | operator cost"); _legend(ax); _panel(ax,"D")
    fig.text(.5,.015,"A9: no downstream (N/A, not 0%). E6 A8 is a rules proxy, not literal LLM; costs are historical and not v2 runtime gate evidence.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig07_ablation",pdf)


def _replay_summary(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("V2 replay: final versus stable, availability and risk",fontsize=16,fontweight="bold",y=.98)
    metrics=data["metrics"]; replay=metrics[metrics.experiment=="v2_replay"]
    for i,lag in enumerate((0,120)):
        ax=axes[0,i]; rows=replay[(replay.release_lag_minutes==lag)&replay.variant.isin(["stable","final"])]; grouped=rows.groupby(["scenario","variant"],sort=True).rmse.mean().unstack(); x=np.arange(len(grouped)); ax.bar(x-.18,grouped.stable,width=.34,color=C["green"],label="Stable"); ax.bar(x+.18,grouped.final,width=.34,color=C["blue"],label="Final"); ax.set_xticks(x,[s.replace("controlled_","") for s in grouped.index],rotation=15); ax.set(ylabel="RMSE (%)",title=f"{lag}-min lag | stable vs final"); _panel(ax,"AB"[i])
        ax=axes[1,i]; rows=replay[(replay.release_lag_minutes==lag)&replay.variant.isin(["stable","final"])]; grouped=rows.groupby(["scenario","variant"],sort=True).availability.mean().unstack(); x=np.arange(len(grouped)); ax.bar(x-.18,grouped.stable,width=.34,color=C["green"],label="Stable"); ax.bar(x+.18,grouped.final,width=.34,color=C["blue"],label="Final"); ax.set_xticks(x,[s.replace("controlled_","") for s in grouped.index],rotation=15); ax.set(ylabel="Availability",title=f"{lag}-min lag | stable vs final",ylim=(.8,1.02)); ax.yaxis.set_major_formatter(PercentFormatter(1)); _panel(ax,"CD"[i])
    handles,labels=axes[0,0].get_legend_handles_labels(); fig.legend(handles,labels,loc="upper center",bbox_to_anchor=(.5,.94),ncol=2,frameon=False,fontsize=8)
    fig.text(.5,.015,"Availability is finite output fraction. Rejected predictions are not silently treated as accurate; controlled stress is not field-fault accuracy.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.88)); _save(fig,output,"fig10_replay",pdf)


def _capability(data, output, pdf):
    fig = plt.figure(figsize=(11, 7.3))
    fig.suptitle("Capability profile: contract-aware matching and E1 evidence", fontsize=16, fontweight="bold", y=.985)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 3.25], left=.075, right=.975, bottom=.12, top=.88, wspace=.25, hspace=.34)
    ax = fig.add_subplot(gs[0, :]); ax.axis("off"); _panel(ax, "A")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    steps = [(.015, .21, "Task / interface", "target · unit · horizon", C["blue"]),
             (.265, .21, "Capability profile", "features · semantics · domain", C["green"]),
             (.515, .21, "Verify / reject", "dependencies · authorization", C["orange"]),
             (.765, .21, "Rank / fallback", "model or operator set", C["purple"])]
    for x, width, title, subtitle, color in steps:
        ax.add_patch(FancyBboxPatch((x, .22), width, .62, boxstyle="round,pad=.015,rounding_size=.055", facecolor="#F8FAFC", edgecolor=color, lw=1.3))
        ax.text(x + .018, .65, title, color=color, fontweight="bold", fontsize=10)
        ax.text(x + .018, .43, subtitle, color=C["black"], fontsize=9)
    for x in (.226, .476, .726):
        ax.add_patch(FancyArrowPatch((x, .53), (x + .035, .53), arrowstyle="-|>", mutation_scale=11, color="#64748B", lw=1.1))
    ax.text(.015, .06, "Profile also carries ID/version, transfer evidence, temporal release, physical bounds and runtime constraints.", fontsize=9, color=C["grey"])

    ax = fig.add_subplot(gs[1, 0]); _panel(ax, "B")
    rows = pd.DataFrame(data["e1"]["rows"])
    methods = ["M1_name_category", "M2_input_names", "M3_semantic_unit_domain", "M4_capability_agent", "M5_capability_rules"]
    names = ["M1", "M2", "M3", "M4", "M5"]
    tasks = [("full_mendeley_si", "Full schema"), ("history_only_si", "History only"), ("wrong_target", "Wrong target"),
             ("wrong_unit", "Wrong unit"), ("missing_hot_blast_temperature", "Hot-blast missing"), ("unsupported_horizon", "Unsupported horizon"),
             ("requires_uncertainty", "Uncertainty required"), ("unknown_feature_set", "Unknown feature set"),
             ("missing_history", "Missing history"), ("preferred_random_forest", "Preferred RF")]
    for j, method in enumerate(methods):
        subset = rows[rows.method == method]
        if len(subset) != len(tasks):
            raise ValueError(f"Expected 10 E1 task rows for {method}")
        exact = int(subset.exact_set_match.sum())
        ax.text(j, -.72, f"{exact}/10", ha="center", va="center", fontsize=9, color=C["blue"] if j >= 3 else C["grey"], fontweight="bold")
        for i, (task, _) in enumerate(tasks):
            item = subset[subset.task_id == task]
            if len(item) != 1:
                raise ValueError(f"Missing E1 task {task} for {method}")
            match = bool(item.iloc[0].exact_set_match)
            color = "#D9EEE8" if match else "#F9E8DD"
            edge = C["green"] if match else C["orange"]
            ax.add_patch(Rectangle((j - .38, i - .32), .76, .64, facecolor=color, edgecolor=edge, lw=.8))
            ax.text(j, i, "1" if match else "0", ha="center", va="center", fontsize=9, color=C["green"] if match else C["orange"], fontweight="bold")
    ax.set(xlim=(-.55, 4.55), ylim=(len(tasks) - .50, -1.05), xticks=range(5), xticklabels=names,
           yticks=range(len(tasks)), yticklabels=[label for _, label in tasks], title="Task-level exact set: 1 = match, 0 = mismatch")
    ax.tick_params(axis="x", top=True, bottom=False, labeltop=True, labelbottom=False, pad=5, labelsize=8)
    ax.tick_params(axis="y", labelsize=8)
    ax.spines["left"].set_visible(False); ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)
    ax.text(0.02, -.05, "10 manually defined tasks; not independent expert labels.", transform=ax.transAxes, ha="left", va="top", fontsize=8.5, color=C["grey"])

    ax = fig.add_subplot(gs[1, 1]); _panel(ax, "C")
    summary = pd.DataFrame(data["e1"]["summary"]).set_index("method").loc[methods].reset_index()
    x = np.arange(len(methods))
    series = [("exact_set_match", "Exact set", C["blue"], "o", "-"), ("f1", "F1", C["orange"], "s", "--"),
              ("incompatible_rejection_rate", "Reject incompatible", C["green"], "D", ":")]
    for key, label, color, marker, ls in series:
        ax.plot(x, summary[key], color=color, marker=marker, markersize=6, lw=1.5, ls=ls, label=label)
    ax.set(xlim=(-.25, 4.25), ylim=(0, 1.16), xticks=x, xticklabels=names, ylabel="Score / rate", title="Aggregate E1 metrics | M1–M5")
    ax.set_yticks([0, .25, .5, .75, 1.0]); ax.set_yticklabels(["0", ".25", ".50", ".75", "1.00"])
    ax.grid(axis="y", color="#E5E7EB", lw=.7, zorder=0)
    ax.text(3.5, 1.07, "M4 = M5 = 1.00", ha="center", va="center", fontsize=9, fontweight="bold", color=C["blue"])
    ax.text(.04, .98, "M3 sole miss: uncertainty", transform=ax.transAxes, fontsize=8.5, color=C["grey"], ha="left", va="top")
    ax.legend(loc="lower right", frameon=False, ncol=1, fontsize=9, handlelength=2)
    fig.text(.5, .035, "M1 name/category; M2 input names; M3 semantics/units/domain; M4 deterministic capability planning; M5 full-profile rules.", ha="center", fontsize=9, color=C["grey"])
    fig.text(.5, .012, "M4 and M5 tie: evidence for complete contracts, not for a literal LLM advantage. The task matrix exposes the M3 failure.", ha="center", fontsize=9, color=C["grey"])
    _save(fig, output, "fig02_capability", pdf)


def _transfer_predictions(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Transfer: observed versus predicted Si (fold 2, 5% budget)",fontsize=16,fontweight="bold",y=.98)
    raw=data["transfer"]
    for i,lag in enumerate((0,120)):
        frame=raw[(raw.release_lag_minutes==lag)&(raw.fold==2)&(raw.budget_fraction==.05)&(raw.seed==42)].sort_values("target_time")
        ax=axes[0,i]; ax.scatter(frame.y_true,frame.A0_optimized,s=7,alpha=.3,color=C["blue"],edgecolors="none"); ax.plot([0,3.2],[0,3.2],"--",color=C["orange"],lw=1.2); ax.set(xlim=(0,3.2),ylim=(0,3.2),xlabel="Observed Si (%)",ylabel="A0 predicted Si (%)",title=f"Parity | {lag}-min lag"); metric=score(frame.y_true,frame.A0_optimized); ax.text(.04,.95,f"n={metric['n']}  RMSE={metric['rmse']:.3f}\nMAE={metric['mae']:.3f}  R²={metric['r2']:.3f}",transform=ax.transAxes,va="top",fontsize=8,bbox={"facecolor":"white","alpha":.85,"edgecolor":"none"}); _core_inset(ax,frame,"A0_optimized"); _panel(ax,"AB"[i])
        ax=axes[1,i]; show=frame.iloc[:180]; ax.plot(show.target_time,show.y_true,color=C["black"],lw=1.1,label="Observed"); ax.plot(show.target_time,show.A0_optimized,color=C["blue"],lw=1,label="A0 / T1"); ax.plot(show.target_time,show.T0_from_scratch,color=C["orange"],lw=.9,ls="--",label="T0 scratch"); ax.plot(show.target_time,show.T2_fine_tune,color=C["green"],lw=.9,ls=":",label="T2 fine-tune"); ax.set(xlabel="Target time",ylabel="Si (%)",title=f"First 180 held-out targets | {lag}-min lag"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"CD"[i])
    fig.text(.5,.015,"A0 equals T1 in this holdout; T0/T2 are raw numerical baselines. The 5% budget is representative, not a cross-device transfer test.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig11_transfer_predictions",pdf)


def _historical_e2_predictions(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Historical E2: observed versus predicted Si (5% budget)",fontsize=16,fontweight="bold",y=.98)
    for i,lag in enumerate((0,120)):
        frame=data["e2_raw"]; frame=frame[(frame.release_lag_minutes==lag)&(frame.budget_fraction==.05)&(frame.seed==42)].sort_values("target_time")
        ax=axes[0,i]; ax.hexbin(frame.y_true,frame.T1_direct,gridsize=42,mincnt=1,cmap="Blues",linewidths=0); ax.plot([-.6,3.2],[-.6,3.2],"--",color=C["orange"],lw=1.2); ax.set(xlim=(-.6,3.2),ylim=(-.6,3.2),xlabel="Observed Si (%)",ylabel="T1 predicted Si (%)",title=f"Parity | {lag}-min lag | T1 direct"); metric=score(frame.y_true,frame.T1_direct); ax.text(.04,.95,f"n={metric['n']}  RMSE={metric['rmse']:.3f}\nMAE={metric['mae']:.3f}  R²={metric['r2']:.3f}",transform=ax.transAxes,va="top",fontsize=8,bbox={"facecolor":"white","alpha":.85,"edgecolor":"none"}); _core_inset(ax,frame,"T1_direct"); _panel(ax,"AB"[i])
        ax=axes[1,i]; show=frame.iloc[:180]; ax.plot(show.target_time,show.y_true,color=C["black"],lw=1.1,label="Observed"); ax.plot(show.target_time,show.T1_direct,color=C["blue"],lw=1.1,label="T1 direct"); ax.plot(show.target_time,show.T0_from_scratch,color=C["orange"],lw=.9,ls="--",label="T0 scratch"); ax.plot(show.target_time,show.T2_fine_tune,color=C["green"],lw=.9,ls="-.",label="T2 fine-tune"); ax.plot(show.target_time,show.T6_agent_selection,color=C["purple"],lw=1.2,ls=":",label="T6 capability"); ax.set(xlabel="Target time",ylabel="Si (%)",title=f"First 180 historical test targets | {lag}-min lag"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"CD"[i])
    fig.text(.5,.015,"Single historical time split; seed 42, 5% budget. T6 selects T2 at both lags in this run (curves overlap); full E2 raw export is available.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig13_historical_e2",pdf)


def _historical_predictions(data, output, pdf):
    fig,axes=plt.subplots(2,2,figsize=(11,8)); fig.suptitle("Historical E3–E6: observed versus predicted Si",fontsize=16,fontweight="bold",y=.98)
    ax=axes[0,0]; frame=data["e3_representative"]; frame=frame[(frame.release_lag_minutes==0)&(frame.scenario_id=="mcar_r0.30_s42")].sort_values("target_time").iloc[:180]; ax.plot(frame.target_time,frame.y_true,color=C["black"],lw=1.1,label="Observed"); ax.plot(frame.target_time,frame.m2,color=C["orange"],lw=1,ls="--",label="M2 KNN"); ax.plot(frame.target_time,frame.m7,color=C["blue"],lw=1,label="M7 agent"); ax.plot(frame.target_time,frame.m3,color=C["green"],lw=.9,ls=":",label="M3 MICE"); ax.set(title="E3 | MCAR 30%, seed 42, lag 0",ylabel="Si (%)",xlabel="Target time"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"A")
    ax=axes[0,1]; frame=data["e4_raw"]; frame=frame[(frame.release_lag_minutes==0)&(frame.split=="test")&(frame.seed==42)].sort_values("target_time").iloc[:180]; ax.plot(frame.target_time,frame.y_true,color=C["black"],lw=1.1,label="Observed"); ax.plot(frame.target_time,frame.base_prediction,color=C["blue"],lw=1,label="Base Ridge"); ax.set(title="E4 | controlled diagnosis, seed 42, lag 0",ylabel="Si (%)",xlabel="Target time"); ax.tick_params(axis="x",rotation=25); _legend(ax); _panel(ax,"B")
    ax=axes[1,0]; frame=data["e5_raw"]; frame=frame[(frame.release_lag_minutes==0)&(frame.scenario=="stress")&(frame.seed==42)].sort_values("target_time"); ax.plot(frame[frame.strategy=="S0_static"].target_time.iloc[:180],frame[frame.strategy=="S0_static"].y_true.iloc[:180],color=C["black"],lw=1.1,label="Observed")
    for variant,color,ls in (("S0_static",C["green"],"--"),("S3_online",C["blue"],"-"),("S5_gated",C["orange"],":")):
        item=frame[frame.strategy==variant].iloc[:180]; ax.plot(item.target_time,item.prediction,color=color,lw=1,ls=ls,label=variant)
    ax.set(title="E5 | stress, seed 42, lag 0",ylabel="Si (%)",xlabel="Target time"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"C")
    ax=axes[1,1]; frame=data["e6_representative"]; frame=frame[(frame.release_lag_minutes==0)&(frame.fold==2)&(frame.scenario=="stress")&(frame.seed==42)].sort_values("target_time"); ax.plot(frame[frame.variant=="A0_full"].target_time.iloc[:180],frame[frame.variant=="A0_full"].y_true.iloc[:180],color=C["black"],lw=1.1,label="Observed")
    for variant,color,ls in (("A0_full",C["blue"],"-"),("S0_static",C["green"],"--"),("S3_online",C["orange"],":")):
        item=frame[frame.variant==variant].iloc[:180]; ax.plot(item.target_time,item.prediction,color=color,lw=1,ls=ls,label=variant)
    ax.set(title="E6 | fold 2 stress, seed 42, lag 0",ylabel="Si (%)",xlabel="Target time"); ax.tick_params(axis="x",rotation=25); _legend(ax,ncol=2); _panel(ax,"D")
    fig.text(.5,.015,"Representative 180-target windows only; full raw predictions remain in phase reports. E3 M7 finite outputs equal KNN; gaps are rejection.",ha="center",fontsize=8,color=C["grey"])
    fig.tight_layout(rect=(0,.04,1,.95)); _save(fig,output,"fig12_historical_predictions",pdf)


def _gallery(output: Path, figures: list[dict[str,str]]) -> None:
    cards=[]
    for item in figures:
        svg=(output / f"{item['key']}.svg").read_text(encoding="utf-8"); encoded=base64.b64encode(svg.encode()).decode()
        cards.append(f"<article><h2>{html.escape(item['title'])}</h2><p>{html.escape(item['caption'])}</p><img alt=\"{html.escape(item['title'])}\" src=\"data:image/svg+xml;base64,{encoded}\"><p><a href=\"{item['key']}.png\">PNG 300 dpi</a> · <a href=\"{item['key']}.svg\">SVG</a> · <a href=\"{item['key']}.pdf\">PDF</a></p></article>")
    body="""<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Agentic Soft Sensing — 科学图集</title><style>body{margin:0;background:#f3f6fb;color:#111827;font:15px system-ui,sans-serif}header{padding:28px 6vw;background:#0f172a;color:white}main{max-width:1200px;margin:auto;padding:24px}article{background:white;border:1px solid #e5e7eb;border-radius:12px;padding:20px;margin:0 0 24px}img{width:100%;height:auto;display:block}h1,h2{margin:0 0 10px}p{line-height:1.6}a{color:#0072b2}small{color:#64748b}</style></head><body><header><h1>Agentic Soft Sensing v2 — 科学图集</h1><p>实测与预测、迁移、缺失、诊断、生命周期与消融。图中英文标签；中文说明；离线自包含。</p></header><main>"""+"".join(cards)+"</main></body></html>"
    (output / "FIGURE_GALLERY.html").write_text(body,encoding="utf-8")


def render(data: dict[str,Any], output: Path) -> list[dict[str,str]]:
    _style(); output.mkdir(parents=True,exist_ok=True)
    figures=[{"key":"fig01_framework","title":"Figure 1. Agentic Soft Sensing framework","caption":"原稿 Figure 1：六职责统一编排、专业工具与独立准入；外部数据仍阻塞。"},{"key":"fig02_capability","title":"Figure 2. Capability profile and model/operator matching","caption":REVISED_CAPTIONS["fig02_capability"]},{"key":"fig03_transfer","title":"Figure 3. Transfer budgets and held-out paired effects","caption":REVISED_CAPTIONS["fig03_transfer"]},{"key":"fig04_missing_heat","title":"Figure 4. Missingness effects versus KNN","caption":REVISED_CAPTIONS["fig04_missing_heat"]},{"key":"fig05_diagnosis","title":"Figure 5. Controlled diagnosis and uncertainty","caption":"原稿 Figure 5：E4 受控诊断 F1、真值/预测事件及不确定性覆盖。"},{"key":"fig06_lifecycle","title":"Figure 6. Lifecycle and causal rollback","caption":"原稿 Figure 6：历史 E5 S0–S5 与 v2 受控可恢复偏移；回退后候选曲线为反事实。"},{"key":"fig07_ablation","title":"Figure 7. Ablation and operator cost","caption":"原稿 Figure 7：合成 A0–A9、历史 E6 生命周期与算子成本；A8 是规则代理，非字面 LLM。"},{"key":"fig08_baseline","title":"Figure S1. Baseline observed versus predicted Si","caption":"补充：Phase 1 Ridge 与 Persistence；完整测试集散点、核心区间放大及前 180 个目标的时间序列。"},{"key":"fig09_missing_predictions","title":"Figure S2. Missingness observed versus predicted Si","caption":"补充：折 2、MCAR 30%、seed 42；时间序列、全样本 parity 与核心区间放大。"},{"key":"fig10_replay","title":"Figure S3. V2 replay performance and availability","caption":"补充：14 次真实工作流回放；最终/稳定模型 RMSE 与可用率。"},{"key":"fig11_transfer_predictions","title":"Figure S4. Transfer observed versus predicted Si","caption":"补充：折 2、5% 标签预算、seed 42；A0/T1、T0 与 T2 的实测/预测对照。"},{"key":"fig12_historical_predictions","title":"Figure S5. Historical E3–E6 observed versus predicted Si","caption":"补充：历史 E3、E4、E5、E6 代表场景的前 180 个目标；完整原始预测保留在历史报告。"},{"key":"fig13_historical_e2","title":"Figure S6. Historical E2 observed versus predicted Si","caption":"补充：历史 E2 单切分、5% 标签预算、seed 42；T1 直传、T0 从头、T2 微调与 T6 能力选择；全量原始预测已补导出。"}]
    for stale in ("fig02_baseline","fig05_missing_predictions","fig06_diagnosis","fig07_lifecycle","fig08_ablation","fig09_replay"):
        for ext in ("png","svg","pdf"):
            path=output/f"{stale}.{ext}"
            if path.exists(): path.unlink()
    with PdfPages(output / "FIGURES.pdf") as pdf:
        _framework(output,pdf); _capability(data,output,pdf); _transfer(data,output,pdf); _missing_heat(data,output,pdf); _diagnosis(data,output,pdf); _lifecycle(data,output,pdf); _ablation(data,output,pdf); _baseline(data,output,pdf); _missing_predictions(data,output,pdf); _replay_summary(data,output,pdf); _transfer_predictions(data,output,pdf); _historical_predictions(data,output,pdf); _historical_e2_predictions(data,output,pdf)
    _gallery(output,figures)
    pd.DataFrame(figures).to_csv(output / "figure_index.csv",index=False)
    return figures
