"""Publication-grade offline figures for 2.1 feedback and admission evidence."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
import numpy as np
import pandas as pd

C = {"blue": "#0072B2", "orange": "#D55E00", "green": "#009E73", "purple": "#CC79A7", "gold": "#E69F00", "sky": "#56B4E9", "black": "#171717", "grey": "#667085", "light": "#E5E7EB"}
PALETTE = [C["blue"], C["orange"], C["green"], C["purple"], C["gold"], C["sky"]]
METHOD_COLORS = {"F3_feedback": C["blue"], "A0_2.0": C["purple"], "A8_fixed_rules": C["orange"], "A9_fixed_PLS": C["grey"], "B0_strongest_fixed": C["black"], "B1_stable_fixed": C["sky"], "A7_FLAML": C["green"], "F0_raw_rank": C["gold"], "F1_residual": C["sky"], "F2_hybrid": C["purple"]}
METHOD_LABELS = {"F3_feedback": "F3 feedback", "A0_2.0": "A0 2.0", "A8_fixed_rules": "A8 fixed rules", "A9_fixed_PLS": "A9 fixed PLS", "B0_strongest_fixed": "B0 strongest", "B1_stable_fixed": "B1 stable", "A7_FLAML": "A7 FLAML", "F0_raw_rank": "F0 raw rank", "F1_residual": "F1 residual", "F2_hybrid": "F2 hybrid"}


def _style():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10, "legend.fontsize": 8, "xtick.labelsize": 8, "ytick.labelsize": 8, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9CA3AF", "axes.labelcolor": C["black"], "xtick.color": "#374151", "ytick.color": "#374151", "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white", "pdf.fonttype": 42, "svg.fonttype": "none", "axes.grid": False})


def _panel(ax, label):
    ax.text(-.08, 1.04, label, transform=ax.transAxes, fontsize=13, fontweight="bold", va="bottom", ha="left", color=C["black"])


def _save(fig, output: Path, key: str, pdf: PdfPages, dpi: int):
    for ext in ("png", "svg", "pdf"):
        fig.savefig(output / f"{key}.{ext}", dpi=dpi if ext == "png" else None, bbox_inches="tight", pad_inches=.12)
    pdf.savefig(fig, bbox_inches="tight", pad_inches=.12); plt.close(fig)


def _framework(output, pdf, dpi):
    fig, ax = plt.subplots(figsize=(13.5, 6.3)); ax.set_xlim(0, 15); ax.set_ylim(0, 7); ax.axis("off")
    fig.suptitle("Feedback-enabled Agentic Soft Sensing: evidence and admission boundaries", x=.5, y=.985, fontsize=17, fontweight="bold")
    boxes = [(0.25,4.0,2.3,2.1,"A  Observe",["Outer timestamp split","Development rows only","60-min horizon","Lag 0 / 120 min"],C["blue"]),(2.95,4.0,2.3,2.1,"B  Diagnose",["Train OOF residuals","Residual feature rank","Raw-target baseline","No holdout feedback"],C["green"]),(5.65,4.0,2.3,2.1,"C  Revise",["Round 1: features","Round 2: OOF hybrid","Round 3: expand on fail","Inner validation only"],C["purple"]),(8.35,4.0,2.3,2.1,"D  Verify",["Margin + block stability","Independent gate","Fallback: stable B1","Selection frozen"],C["orange"]),(11.05,4.0,3.6,2.1,"E  Admit / monitor",["Shadow-first, causal labels","20 released pairs","Reject / promote / rollback","Production approval: false"],C["sky"])]
    for x,y,w,h,title,lines,color in boxes:
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=.08,rounding_size=.12",facecolor="#F8FAFC",edgecolor=color,linewidth=1.8)); ax.text(x+.14,y+h-.28,title,color=color,fontweight="bold",fontsize=11)
        for i,line in enumerate(lines): ax.text(x+.14,y+h-.62-i*.34,line,fontsize=9,color=C["black"])
    for (x,y,w,h,*_) in boxes[:-1]: ax.add_patch(FancyArrowPatch((x+w+.06,y+h/2),(x+w+.34,y+h/2),arrowstyle="-|>",mutation_scale=15,color="#64748B",lw=1.5))
    ax.add_patch(FancyArrowPatch((12.8,3.9),(12.8,2.65),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5)); ax.add_patch(FancyArrowPatch((12.8,2.65),(4.05,2.65),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5)); ax.add_patch(FancyArrowPatch((4.05,2.65),(4.05,3.9),arrowstyle="-|>",mutation_scale=16,color=C["grey"],lw=1.5)); ax.text(8.4,2.85,"Versioned knowledge: time-filtered failures, feature demotion, audit ledger",ha="center",fontsize=10,color=C["grey"])
    ax.add_patch(Rectangle((.25,.35),14.4,1.65,facecolor="#F8FAFC",edgecolor="#CBD5E1",lw=1)); ax.text(.45,1.67,"Evidence boundary",fontweight="bold",fontsize=10,color=C["black"]); ax.text(.45,1.18,"Real: Mendeley single asset; nested disjoint holdouts only. Outer validation and final test are sealed.",fontsize=9); ax.text(.45,.75,"Synthetic: known-truth interventions and wrong/good-then-bad updates only; not field, cross-device or LLM evidence.",fontsize=9)
    _save(fig,output,"fig01_feedback_framework",pdf,dpi)


def _real_comparison(real, output, pdf, dpi):
    if not real: return
    rows = real["rows"]; stats = real["statistics"]; methods = ["F3_feedback", "A0_2.0", "A8_fixed_rules", "A9_fixed_PLS", "B0_strongest_fixed", "B1_stable_fixed", "A7_FLAML"]
    fig, axes = plt.subplots(2,2,figsize=(11.5,8.2)); fig.suptitle("Real nested holdouts: feedback versus strong fixed and 2.0 comparators",fontsize=16,fontweight="bold",y=.985)
    for i, lag in enumerate(sorted({r["release_lag_minutes"] for r in rows})):
        ax = axes[0,i]; subset = [r for r in rows if r["release_lag_minutes"] == lag]
        for j, method in enumerate(methods):
            vals = [r["methods"].get(method, {}).get("holdout", {}).get("rmse") for r in subset]
            if all(v is None for v in vals): continue
            for fold, val in enumerate(vals):
                if val is None: continue
                ax.scatter(j + (fold-.5)*.12, val, s=48, marker="o" if fold == 0 else "s", color=METHOD_COLORS[method], edgecolors="white", linewidths=.5, zorder=3)
            ax.plot([j-.08,j+.08],[np.mean([v for v in vals if v is not None])]*2,color=METHOD_COLORS[method],lw=1.4)
        ax.set(xticks=range(len(methods)),xticklabels=[METHOD_LABELS[m] for m in methods],ylabel="RMSE (Si percentage points)",title=f"{lag}-min lag | fold 1 (circle), fold 2 (square)"); ax.tick_params(axis="x",rotation=20); ax.grid(axis="y",color="#E5E7EB",lw=.6); _panel(ax,"AB"[i])
        ax = axes[1,i]; subset_stats = [s for s in stats if s["release_lag_minutes"] == lag and s["variant"] == "F3_feedback"]
        order = ["B1_stable_fixed", "B0_strongest_fixed", "A0_2.0", "A8_fixed_rules", "A9_fixed_PLS", "F0_raw_rank", "A7_FLAML"]
        y = 0
        for baseline in order:
            row = next((s for s in subset_stats if s["baseline"] == baseline), None)
            if not row or row.get("delta_rmse") is None: continue
            lo,hi = row["ci_low"],row["ci_high"]; ax.plot([lo,hi],[y,y],color=METHOD_COLORS.get(baseline,C["grey"]),lw=1.4); ax.scatter(row["delta_rmse"],y,s=48,color=METHOD_COLORS.get(baseline,C["grey"]),edgecolors="white",linewidths=.5); y += 1
        n_blocks = subset_stats[0]["n_blocks"] if subset_stats else 0
        ax.axvline(0,color="#64748B",ls="--",lw=1); ax.set(yticks=range(y),yticklabels=[METHOD_LABELS.get(b,b) for b in order[:y]],xlabel="ΔRMSE (F3 − comparator; negative is better)",title=f"{lag}-min lag | {n_blocks} paired 7-day blocks, 95% CI"); ax.grid(axis="x",color="#E5E7EB",lw=.6); _panel(ax,"CD"[i])
    fig.text(.5,.025,"Seed 42 is the paired representative; mean seed RMSE is separate. Nested holdouts are reused for exploratory policy comparison, not independent confirmation.",ha="center",fontsize=8.5,color=C["grey"]); fig.subplots_adjust(left=.09,right=.97,top=.88,bottom=.16,wspace=.28,hspace=.55); _save(fig,output,"fig02_real_comparison",pdf,dpi)


def _feedback_rounds(real, synthetic, output, pdf, dpi):
    if not real and not synthetic: return
    fig, axes = plt.subplots(2,2,figsize=(11.5,8.2)); fig.suptitle("Feedback revisions: ablation, negative controls and feature evidence",fontsize=16,fontweight="bold",y=.985)
    ax = axes[0,0]
    if real:
        methods = ["F0_raw_rank","F1_residual","F2_hybrid","F3_feedback"]
        labels = []; markers = ["o","s","^","D"]
        for fold_i,row in enumerate(real["rows"]):
            label=f"{row['release_lag_minutes']}m/{row['fold']}"; labels.append(label); base = row["methods"]["B0_strongest_fixed"]["holdout"]["rmse"]
            for j,m in enumerate(methods):
                val = row["methods"].get(m,{}).get("holdout",{}).get("rmse")
                if val is not None: ax.scatter(j+(fold_i-1.5)*.10,val-base,s=45,marker=markers[fold_i%4],color=METHOD_COLORS[m],edgecolors="white",linewidths=.4)
        ax.axhline(0,color="#64748B",ls="--",lw=1); ax.set(xticks=range(len(methods)),xticklabels=[METHOD_LABELS[m] for m in methods],ylabel="ΔRMSE vs strongest fixed",title="Real: method ablation by fold"); ax.tick_params(axis="x",rotation=15); ax.grid(axis="y",color="#E5E7EB",lw=.6)
        handles=[Line2D([0],[0],marker=markers[i],color=C["grey"],linestyle="none",markersize=5,label=label) for i,label in enumerate(labels)]; ax.legend(handles=handles,frameon=False,ncol=2,loc="upper center",bbox_to_anchor=(.5,-.26),borderaxespad=0,fontsize=7)
    _panel(ax,"A")
    ax = axes[0,1]
    if synthetic:
        rows = synthetic["feedback"]["rows"]; scenarios = list(dict.fromkeys(r["scenario"] for r in rows)); pos = np.arange(len(scenarios))
        for method in ("A9_fixed_PLS","F3_feedback","A8_fixed_rules"):
            values = []
            for scenario in scenarios:
                vals = [r["methods"].get(method,{}).get("test",{}).get("rmse") for r in rows if r["scenario"] == scenario]; values.append([v for v in vals if v is not None])
            means = [np.mean(v) if v else np.nan for v in values]; stds = [np.std(v) if v else 0 for v in values]
            ax.errorbar(pos,means,yerr=stds,fmt="o-",color=METHOD_COLORS.get(method,C["grey"]),ms=5,lw=1.2,capsize=3,label=METHOD_LABELS.get(method,method))
        ax.set(xticks=pos,xticklabels=[s.replace("_","\n") for s in scenarios],ylabel="Test RMSE (synthetic units)",title="Synthetic: mean ± SD across 3 seeds"); ax.grid(axis="y",color="#E5E7EB",lw=.6); ax.legend(frameon=False,ncol=3,loc="upper center",bbox_to_anchor=(.5,1.18))
    _panel(ax,"B")
    ax = axes[1,0]
    if real:
        rows = real["rows"]
        def selection(r): return r["selected_id"] if r["selected_id"].startswith("F") else f"fallback:{r['selected_id']}"
        names = sorted({selection(r) for r in rows},key=lambda name:(name.startswith("fallback"),name))
        def label(name):
            if name.startswith("fallback:"): return "B1: " + name.split(":",1)[1].replace("_"," ").replace("pls","PLS").replace("ridge","Ridge")
            return name.replace("_"," ").replace("pls","PLS").replace("ridge","Ridge")
        for i,r in enumerate(rows):
            name=selection(r); y=names.index(name); feedback=not name.startswith("fallback"); color=C["blue"] if feedback else C["grey"]
            ax.scatter(i,y,s=125,marker="D" if feedback else "o",color=color,edgecolors="white",linewidths=.8,zorder=3)
            gate={"shadow_only":"shadow","keep_baseline":"fallback"}.get(r["gate"]["decision"],r["gate"]["decision"].replace("_"," "))
            ax.annotate(gate,(i,y),xytext=(0,11),textcoords="offset points",ha="center",va="bottom",fontsize=7,color=color)
        ax.set(xticks=range(len(rows)),xticklabels=[f"{r['release_lag_minutes']}m/fold{r['fold'].replace('fold','')}" for r in rows],yticks=range(len(names)),yticklabels=[label(n) for n in names],xlim=(-.5,len(rows)-.5),ylim=(len(names)-.5,-.5),xlabel="Nested fold (label-release lag)",title="Real: frozen feedback decisions by fold"); ax.grid(color="#E5E7EB",lw=.6); ax.set_axisbelow(True)
    _panel(ax,"C")
    ax = axes[1,1]
    if real:
        labels = []; overlaps = []
        for r in real["rows"]:
            raw = {x["feature"] for x in r["raw_ranking"][:12]}; residual = {x["feature"] for x in r["residual_ranking"][:12]}; labels.append(f"{r['release_lag_minutes']}m/{r['fold']}"); overlaps.append(len(raw&residual)/len(raw|residual) if raw|residual else 0)
        ax.bar(range(len(labels)),overlaps,color=C["green"]); ax.set(xticks=range(len(labels)),xticklabels=labels,ylim=(0,1),ylabel="Jaccard overlap (top 12)",title="Real: raw-target vs residual ranking"); ax.grid(axis="y",color="#E5E7EB",lw=.6)
    _panel(ax,"D")
    fig.text(.5,.025,"Synthetic truth is evaluation-only. Feature association is not causal importance; negative controls are retained.",ha="center",fontsize=8.5,color=C["grey"]); fig.subplots_adjust(left=.09,right=.97,top=.86,bottom=.14,wspace=.28,hspace=.55); _save(fig,output,"fig03_feedback_rounds",pdf,dpi)


def _runtime(real, synthetic, output, pdf, dpi):
    if not real and not synthetic: return
    fig, axes = plt.subplots(2,2,figsize=(11.5,8.2)); fig.suptitle("Runtime admission: shadow-first in controlled update replays",fontsize=16,fontweight="bold",y=.985)
    ax = axes[0,0]
    if real:
        rows = real["runtime"]; labels = [f"{r['release_lag_minutes']}m/{r['fold']}" for r in rows]; x = np.arange(len(rows))
        ax.bar(x-.18,[r["gate"]["legacy_wrong_live_fraction"] for r in rows],.32,color=C["orange"],label="Legacy gated"); ax.bar(x+.18,[r["gate"]["wrong_live_fraction"] for r in rows],.32,color=C["blue"],label="Shadow-first"); ax.scatter(x+.18,[r["gate"]["wrong_live_fraction"] for r in rows],s=28,color=C["blue"],marker="o",zorder=3)
        ax.set(xticks=x,xticklabels=labels,ylabel="Wrong live fraction",title="Real: controlled wrong update"); ax.legend(frameon=False); ax.grid(axis="y",color="#E5E7EB",lw=.6)
    _panel(ax,"A")
    ax = axes[0,1]
    if real:
        rows = real["runtime"]; labels = [f"{r['release_lag_minutes']}m/{r['fold']}" for r in rows]; x = np.arange(len(rows))
        for method,color in (("static",C["grey"]),("legacy_gated",C["orange"]),("preflight_gate",C["blue"]),("ungated_wrong_update",C["purple"])):
            ax.plot(x,[r["methods"][method]["rmse"] for r in rows],marker="o" if method!="static" else "s",markersize=6 if method!="static" else 8,color=color,lw=1.3,ls="--" if method=="static" else "-",label=method.replace("_"," "))
        ax.set(xticks=x,xticklabels=labels,ylabel="RMSE (Si percentage points)",title="Real: runtime RMSE by policy"); ax.legend(frameon=False,ncol=2); ax.grid(axis="y",color="#E5E7EB",lw=.6)
    _panel(ax,"B")
    ax = axes[1,0]
    if synthetic:
        rows = [r for r in synthetic["runtime"]["rows"] if r["scenario"] == "wrong"]; delays = sorted({r["label_delay_rows"] for r in rows}); x = np.arange(len(delays))
        for key,color,label in (("legacy_wrong_live_fraction",C["orange"],"Legacy gated"),("wrong_live_fraction",C["blue"],"Shadow-first")):
            vals = [[r["gate"][key] for r in rows if r["label_delay_rows"] == d] for d in delays]; ax.errorbar(x,[np.mean(v) for v in vals],yerr=[np.std(v) for v in vals],fmt="o-",color=color,capsize=3,label=label)
        ax.set(xticks=x,xticklabels=[str(d) for d in delays],xlabel="Label delay (rows; 0 = next-row minimum)",ylabel="Wrong live fraction",title="Synthetic: causal delay sensitivity"); ax.legend(frameon=False); ax.grid(axis="y",color="#E5E7EB",lw=.6)
    _panel(ax,"C")
    ax = axes[1,1]
    if synthetic:
        row = next(r for r in synthetic["runtime"]["rows"] if r["scenario"] == "good_then_bad" and r["seed"] == 101 and r["label_delay_rows"] == 3); gate = row["gate"]; start = row["event_start"]; end = row["event_end"]; promo = gate["promoted_at"]; rollback = gate["rollback_at"]
        for y,label,color,lo,hi in ((2,"Shadow",C["sky"],start,promo),(1,"Live",C["green"],promo,rollback),(0,"Stable",C["grey"],rollback,(rollback or end)+18)):
            if lo is None or hi is None: continue
            ax.hlines(y,lo,hi,colors=color,lw=8,alpha=.45); ax.text(start-8,y,label,ha="right",va="center",fontsize=8,color=color)
        for x,label,color,y in ((start,"Proposal",C["orange"],2.35),(promo,"Promote",C["green"],2.10),(end,"Bad revision",C["orange"],2.35),(rollback,"Rollback",C["purple"],2.10)):
            if x is None: continue
            ax.axvline(x,color=color,ls="--",lw=1.2); ax.text(x,y,label,rotation=0,ha="center",fontsize=8,color=color)
        ax.set(xlim=(start-25,(rollback or end)+25),ylim=(-.5,2.7),yticks=[],xlabel="Row index",title="Synthetic: positive candidate then wrong revision")
    _panel(ax,"D")
    fig.text(.5,.025,"Runtime decisions use released labels only; same-row use is forbidden. Controlled injections are not field safety evidence.",ha="center",fontsize=8.5,color=C["grey"]); fig.subplots_adjust(left=.09,right=.97,top=.88,bottom=.14,wspace=.28,hspace=.55); _save(fig,output,"fig04_runtime_admission",pdf,dpi)


def _observed(real, output, pdf, dpi):
    if not real: return
    frame = real["predictions"]; fig, axes = plt.subplots(2,2,figsize=(11.5,8.2)); fig.suptitle("Observed versus predicted Si: feedback and 2.0 on nested holdouts",fontsize=16,fontweight="bold",y=.985)
    for i,lag in enumerate(sorted(frame.release_lag_minutes.unique())):
        subset = frame[frame.release_lag_minutes == lag]
        for j,method in enumerate(("F3_feedback","A0_2.0")):
            ax = axes[i,j]
            if method not in subset: continue
            ax.hexbin(subset.y_true,subset[method],gridsize=60,mincnt=1,cmap="Blues",linewidths=0); ax.plot([-.2,4.5],[-.2,4.5],"--",color=C["orange"],lw=1.2,label="Identity")
            y=subset.y_true.to_numpy(); p=subset[method].to_numpy(); rmse=float(np.sqrt(np.mean((y-p)**2))); bias=float(np.mean(p-y)); outside=int(np.sum((y<.2)|(y>.8))); ax.text(.03,.96,f"n={len(y)}  RMSE={rmse:.3f}\nBias={bias:+.3f}  observed outside core={outside}",transform=ax.transAxes,va="top",fontsize=8,bbox={"facecolor":"white","alpha":.85,"edgecolor":"none"})
            inset=ax.inset_axes([.60,.10,.35,.35]); core=(y>=.2)&(y<=.8)&(p>=.2)&(p<=.8); inset.scatter(y[core],p[core],s=3,alpha=.25,color=C["blue"],edgecolors="none"); inset.plot([.2,.8],[.2,.8],"--",color=C["orange"],lw=.8); inset.set(xlim=(.2,.8),ylim=(.2,.8),xticks=[.2,.5,.8],yticks=[.2,.5,.8],title="Core 0.2–0.8"); inset.tick_params(labelsize=6); inset.title.set_fontsize(7)
            ax.set(xlim=(-.2,4.5),ylim=(-.2,4.5),xlabel="Observed Si (%)",ylabel="Predicted Si (%)",title=f"{lag}-min lag | {METHOD_LABELS[method]}"); _panel(ax,"ABCD"[i*2+j])
    fig.text(.5,.025,"Pooled disjoint nested holdouts; rows are serially correlated. Hexbin density is descriptive, not an independence assumption.",ha="center",fontsize=8.5,color=C["grey"]); fig.subplots_adjust(left=.09,right=.97,top=.90,bottom=.11,wspace=.28,hspace=.45); _save(fig,output,"fig05_observed_predicted",pdf,dpi)


def _evidence(output, pdf, dpi):
    rows = [("v1 E1 retrieval","not verified","controlled","not verified"),("v1 E2 transfer","same asset","controlled","blocked"),("v1 E3 missingness","same asset","controlled","not verified"),("v1 E4 intelligence","controlled","controlled","not verified"),("v1 E5 lifecycle","replay","controlled","not verified"),("v1 E6 ablation","same asset","controlled","not verified"),("2.0 E1 predictability","diagnosis","known truth","not verified"),("2.0 E2 feature","nested","controlled","not verified"),("2.0 E3 model","nested","controlled","not verified"),("2.0 E4 process","hypothesis","known truth","not verified"),("2.0 E5 multistage","not verified","controlled","not verified"),("2.0 E6 transfer","same asset","controlled","blocked"),("2.0 E7 safety","injection","controlled","not verified"),("2.0 E8 ablation","nested","controlled","not verified"),("2.1 feedback","nested","known truth","not verified"),("2.1 admission","injection","controlled","not verified")]
    fig, ax = plt.subplots(figsize=(11.5,7.8)); ax.set_xlim(0,4); ax.set_ylim(0,len(rows)+1); ax.axis("off"); fig.suptitle("Evidence map: executed capability versus unverified industrial claims",fontsize=16,fontweight="bold",y=.98)
    headers = ["Experiment","Real evidence","Synthetic / controlled","Cross-device / field"]
    for j,h in enumerate(headers): ax.text(j+.5,len(rows)+.45,h,ha="center",va="center",fontsize=10,fontweight="bold",color=C["black"])
    colors = {"nested":C["blue"],"same asset":C["sky"],"replay":C["sky"],"diagnosis":C["sky"],"hypothesis":C["gold"],"injection":C["orange"],"controlled":C["green"],"known truth":C["green"],"not verified":C["light"],"blocked":C["purple"]}
    for i,row in enumerate(rows):
        y=len(rows)-i-.5; ax.text(.1,y,row[0],va="center",fontsize=9,color=C["black"])
        for j,val in enumerate(row[1:],1):
            ax.add_patch(Rectangle((j+.08,y-.34),.84,.68,facecolor=colors[val],edgecolor="white",linewidth=1)); ax.text(j+.5,y,val,ha="center",va="center",fontsize=8.5,color="white" if val not in ("not verified","hypothesis") else C["black"])
    fig.text(.5,.04,"Status is evidence scope, not a claim of field safety or cross-device transfer. Real E6/E7 interventions are controlled on one asset.",ha="center",fontsize=8.5,color=C["grey"]); fig.subplots_adjust(left=.03,right=.98,top=.90,bottom=.10); _save(fig,output,"fig06_evidence_map",pdf,dpi)


def render(result: dict[str, Any], output: Path) -> list[str]:
    output.mkdir(parents=True,exist_ok=True); _style(); dpi=int(result.get("config",{}).get("figures",{}).get("dpi",300)); real=result.get("real"); synthetic=result.get("synthetic"); names=[]
    with PdfPages(output / "FIGURES.pdf") as pdf:
        _framework(output,pdf,dpi); names.append("fig01_feedback_framework")
        if real: _real_comparison(real,output,pdf,dpi); names.append("fig02_real_comparison")
        if real or synthetic: _feedback_rounds(real,synthetic,output,pdf,dpi); names.append("fig03_feedback_rounds")
        if real or synthetic: _runtime(real,synthetic,output,pdf,dpi); names.append("fig04_runtime_admission")
        if real: _observed(real,output,pdf,dpi); names.append("fig05_observed_predicted")
        _evidence(output,pdf,dpi); names.append("fig06_evidence_map")
    cards=[]
    for name in names:
        encoded=base64.b64encode((output/f"{name}.png").read_bytes()).decode(); cards.append(f'<article><h2>{name}</h2><img src="data:image/png;base64,{encoded}" alt="{name}"><p><a href="{name}.svg">SVG</a> · <a href="{name}.pdf">PDF</a></p></article>')
    html='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agentic Soft Sensing 2.1 Figures</title><style>body{font:15px system-ui;margin:0;background:#f3f5f7;color:#171717}main{max-width:1200px;margin:auto;padding:28px}h1{margin:0 0 8px}article{background:white;border:1px solid #e5e7eb;border-radius:12px;padding:18px;margin:18px 0}img{width:100%;height:auto}a{color:#0072b2}p{color:#667085}</style></head><body><main><h1>Agentic Soft Sensing 2.1 — Figure Gallery</h1><p>Offline, 300-dpi PNG plus vector SVG/PDF. English labels; Chinese report captions.</p>'+''.join(cards)+'</main></body></html>'
    (output/"FIGURE_GALLERY.html").write_text(html,encoding="utf-8")
    return names
