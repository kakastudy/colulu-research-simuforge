"""Chinese performance report with source-traceable tables and figure links."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _fmt(value, digits=4):
    if value is None or (isinstance(value, float) and not np.isfinite(value)) or pd.isna(value): return "—"
    return f"{value:.{digits}f}"


def _pct(value):
    if value is None or pd.isna(value): return "—"
    return f"{value:.2%}"


def _table(headers, rows):
    return ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|", *["| " + " | ".join(str(v) for v in row) + " |" for row in rows], ""]


def _filter(metrics, experiment, **kwargs):
    rows = metrics[metrics.experiment == experiment]
    for key,value in kwargs.items(): rows=rows[rows[key]==value]
    return rows


def write_performance_report(output: Path, data: dict[str,Any], figures: list[dict[str,str]]) -> None:
    m=data["metrics"]; focused=data["focused"]; replay=data["replay_json"]; e3_tie=data["e3_tie"]
    runtime_values=[(row.get("shadow") or {}).get("runtime") or {} for row in replay["rows"]]
    max_wall=max((item.get("candidate_inference_ms_per_row") for item in runtime_values if item.get("candidate_inference_ms_per_row") is not None),default=None)
    max_cpu=max((item.get("candidate_cpu_ms_per_row") for item in runtime_values if item.get("candidate_cpu_ms_per_row") is not None),default=None)
    max_rss=max((item.get("process_rss_mb") for item in runtime_values if item.get("process_rss_mb") is not None),default=None)
    lines=["# Agentic Soft Sensing：研究回溯、缺口补齐与实测/预测性能审查", "", "- 原稿：`/home/user/uploads/Agentic_Soft_Sensing_Research_Framework_and_Experiments.md`，Research Framework v1.0，SHA-256 `bdb2e6dc99ecc5533f8655a82249ce1ce3d7ed37cfdd2fc1668ff81b247fd780`。", "- 本轮默认离线；未发送工业数据、标签或报告。历史字面 LLM 8 个独立合成算子任务不作为迁移/缺失/生命周期收益证据。", "- 研究对象是软测量系统，不是单一高炉模型。Mendeley 仅为单资产时间外验证；受控缺失/漂移不等于现场故障；ZJU 未训练、未合并、未跨设备验证。", "- 图表采用 SCI 常见表达：面板编号、色盲友好配色、identity 线、误差区间、对照、可复现数据与矢量导出；不声称符合某一期刊的投稿规范。", "", "## 1. 本轮审查与补齐", "", "| 原稿/旧审查缺口 | 本轮处理 | 证据与边界 |", "|---|---|---|", "| v2 聚焦实验只有汇总，没有逐行实测/预测 | 新增迁移与缺失宽表 CSV.gz，含 `y_true`、A0、强基线及选中策略别名 | 逐行 RMSE 与原始汇总核对；见 `prediction_audit.csv` |", "| v2 缺失比例漏 20% | 补齐 10/20/30/50%，保留 5 类机制、3 折、3 种子、2 种延迟 | 新反馈网格重新运行；不覆盖历史 E3/E6 |", "| v2 的 `M3_label_history` 与原稿 M3=MICE 同名混淆 | 新增真正的 `M3_mice` 固定基线；旧 `M3_label_history` 保留为明确别名 | MICE 是测试对照，不是 A0 动作；A0 动作集仍为 median/KNN/label history |", "| H7 独立准入缺运行约束 | 新增候选推理 p95、CPU p95、进程峰值 RSS 证据及阈值；缺证据失败关闭 | 只测候选推理与缓存 E3；RSS 是进程峰值，不是候选增量内存 |", "| 回放缺候选反事实和区间导出 | 新增 `candidate_prediction`、`interval_width/lower/upper` | 候选曲线是事后反事实；未部署时不能当实际输出 |", "| 结果缺统一可视化/性能表 | 新增 13 张图（原稿 Figure 1–7 + 6 张实测/预测补充）、PNG/SVG/PDF、图集 HTML、标准化指标与样本 CSV | E1 无数值预测；用检索精确集合/F1 展示 |", "", "## 2. H1–H8 与原稿目标回溯", "", "| 假设 | 当前判断 | 证据/剩余边界 |", "|---|---|---|", "| H1 能力画像 | 检索部分支持 | E1 M4/M5 均为 1.0 并列；不能归因于 LLM；缺独立专家标注与更大任务集 |", "| H2 迁移 | 不支持相对固定直传的普遍收益 | v2 A0 与 T1 在 holdout 30/30 完全并列；相对 T0 在 8/8 有标签条件显著（折 2 配对 Holm）；没有跨设备迁移 |", "| H3 缺失适配 | 相对 Median 有支持；相对 KNN 不普遍支持 | v2 20% 新增；A0 holdout 与 KNN 120/120 并列；全折新增 20% MCAR/lag120 相对 KNN Holm 显著，不能称独立 holdout 收益；相对 Median 39/40 点估计更好、1/40 更差；历史 E3 M7 有限输出与 M2 相同 |", "| H4 拒绝 | 不能普遍支持 | 接受样本误差可反升；报告全样本/接受样本、可用率与拒绝代价 |", "| H5/H6 诊断与智能 | 受控局部支持 | D3 略优于 D1/D2；目标偏移延迟长；无真实故障/专家标签 |", "| H7 受约束部署 | 机制补齐，现场收益未证实 | 独立门控新增运行约束；仍无真实人工审批或生产部署 |", "| H8 保持现有模型 | 有条件支持，非普遍最优 | 历史 E5/E6 的 S3 在线基线仍强；不能声称静态或 A0 普遍最优 |", "", "## 3. 关键性能：实测与预测", "", "### 3.1 Phase 1：完整测试集基线", ""]
    rows=[]
    for lag in (0,120):
        for variant in ("persistence","ridge","pls","svr","random_forest"):
            row=_filter(m,"baseline",release_lag_minutes=lag,variant=variant)
            if row.empty: continue
            r=row.iloc[0]; rows.append([lag,variant,int(r.n),_fmt(r.rmse),_fmt(r.mae),_fmt(r.r2),int(r.physical_violation_count)])
    lines+=_table(["标签延迟（分钟）","模型","n","RMSE (%)","MAE (%)","R²","物理越界数"],rows)
    lines += ["说明：Phase 1 是原始数值基线；Ridge 在 120 分钟场景可能产生负预测，已明确计数并保留，不静默裁剪。v2 真实工作流稳定模型在输出层做物理投影；迁移聚焦原始数值对照仍单独标注。", "", "### 3.2 v2 迁移：A0、直传、从头训练", ""]
    rows=[]
    for lag in (0,120):
        for budget in sorted(focused["config"]["target_label_budgets"]):
            values=[]
            for variant in ("A0_optimized","A3_direct","T0_from_scratch","T2_fine_tune","legacy_A0"):
                row=_filter(m,"v2_transfer",release_lag_minutes=lag,budget_fraction=budget,variant=variant)
                values.append(_fmt(row.iloc[0].rmse) if not row.empty else "—")
            rows.append([lag,_pct(budget),*values])
    lines+=_table(["延迟","预算","A0 优化","T1 直传","T0 从头","T2 微调","旧 A0"],rows)
    lines += ["`RMSE` 为三折×三种子逐行误差合并后的 pooled RMSE；重复种子不是独立设备。A0 与 T1 在 fold 2 的 30/30 条件完全相同；相对 T0 在 8/8 有标签条件的独立 holdout 配对 Holm p=0.005994，0% 的 T0 不可用。折 2 配对差与 95% 区间见 `holdout_statistics.csv`。", "", "#### 历史 E2：单一时间切分（不与 v2 三折混合）", ""]
    rows=[]
    for lag in (0,120):
        for budget in (0,.01,.05,.10,.20):
            values=[]
            for variant in ("T0_from_scratch","T1_direct","T2_fine_tune","T6_agent_selection"):
                row=_filter(m,"E2",release_lag_minutes=lag,budget_fraction=budget,variant=variant)
                values.append(_fmt(row.iloc[0].rmse) if not row.empty else "—")
            rows.append([lag,_pct(budget),*values])
    lines += _table(["延迟","预算","T0 从头","T1 直传","T2 微调","T6 能力选择"],rows)
    lines += ["历史 E2 的 T1 在 10/10 条件最低或并列；T6 的选择正确率在部分小预算条件为 0.333–0.667，不能据此声称策略普遍正确。历史 E2 原先仅存汇总；本轮在不覆盖原报告的前提下用相同配置重建全量测试预测（39,840 行），逐运行核对原 JSON，12 个零预算 T0/T2 不可用；见 `historical_e2_test_predictions.csv.gz` 与 `prediction_audit.csv`。", "", "### 3.3 v2 缺失：5 机制×4 比例", ""]
    rows=[]
    for lag in (0,120):
        for mechanism in ("mcar","continuous","structural","importance","joint"):
            for ratio in (.1,.2,.3,.5):
                values=[]
                for variant in ("A0_optimized","M2_knn","M3_mice","M1_median"):
                    row=_filter(m,"v2_missing",release_lag_minutes=lag,mechanism=mechanism,ratio=ratio,variant=variant)
                    values.append(_fmt(row.iloc[0].rmse) if not row.empty else "—")
                rows.append([lag,mechanism,_pct(ratio),*values])
    lines+=_table(["延迟","机制","比例","A0 优化","KNN","MICE","Median"],rows)
    lines += [f"本节表与点估计使用三折×三种子逐行 pooled RMSE；v2 框架报告的算术均值口径单独标注，不能混用。v2 新增 20% 后，A0 在 fold 2 对 KNN 120/120 条件完全相同；全折点估计相对 KNN 在 40 个延迟×机制×比例条件中有 8 好、30 平、2 差，其中 lag120/importance10%（Δ=-0.002954，p_Holm=.007992）与新增 lag120/MCAR20%（Δ=-0.000163，p_Holm=.015984）显著；这不是独立 holdout 收益。相对 Median 为 39 好/1 差（lag120/structural20%）；相对 MICE 为 40/40 点估计更好；相对 legacy A0 为 30 好/3 平/7 差（算术均值口径为 29/3/8）。历史 E3 M7 有限输出与 M2 KNN 比较 `{e3_tie['finite_pairs']}` 对，最大绝对差 `{e3_tie['max_abs_difference']:.3e}`，差异对数 `{e3_tie['different_pairs']}`；拒绝另计。", "", "#### 历史 E3：MCAR 30% 汇总（拒绝与强制输出分开）", ""]
    rows=[]
    for lag in (0,120):
        for variant in ("M0_complete_oracle","M1_median","M2_knn","M3_mice","M5_specialist","M6_rules","M7_agentic"):
            row=_filter(m,"E3_summary",release_lag_minutes=lag,mechanism="mcar",ratio=.3,variant=variant)
            if not row.empty:
                r=row.iloc[0]; rows.append([lag,variant,_fmt(r.rmse),_fmt(r.accepted_rmse),_pct(r.availability),_pct(r.coverage)])
    lines += _table(["延迟","方法","全样本 RMSE","接受样本 RMSE","可用率","覆盖率"],rows)
    lines += ["M7 的全样本 RMSE 是强制输出，有限值与 KNN 相同；接受样本 RMSE 与可用率另列。拒绝并不保证风险下降。", "", "### 3.4 E4：受控诊断与不确定性", ""]
    rows=[]
    for lag in (0,120):
        for variant in ("D0_none","D1_zscore","D2_rules","D3_agent_verified"):
            row=_filter(m,"E4_diagnosis",release_lag_minutes=lag,variant=variant)
            if row.empty: continue
            r=row.iloc[0]; rows.append([lag,variant,_fmt(r.f1),_fmt(r.precision),_fmt(r.recall),_fmt(r.type_accuracy),_fmt(r.event_detection_rate)])
    lines+=_table(["延迟","方法","F1","Precision","Recall","类型准确率","事件检测率"],rows)
    rows=[]
    for lag in (0,120):
        for scenario in ("clean","stress"):
            for variant in ("U1_global","U2_state","U3_ensemble"):
                row=_filter(m,"E4_uncertainty",release_lag_minutes=lag,scenario=scenario,variant=variant)
                if row.empty: continue
                r=row.iloc[0]; rows.append([lag,scenario,variant,_pct(r.coverage),_fmt(r.brier),_fmt(r.ece)])
    lines+=_table(["延迟","场景","方法","覆盖率","Brier","ECE"],rows)
    lines += ["诊断类型准确率、事件检测率和“事件内出现过正确类型”是不同指标；不能把后者写成 100% 类型准确率。概率事件由验证分位数定义，不是现场事故概率。", "", "### 3.5 E5/E6 生命周期对照", ""]
    rows=[]
    for lag in (0,120):
        for scenario in ("clean","stress"):
            for variant in ("S0_static","S3_online","S4_shadow","S5_gated"):
                row=_filter(m,"E5",release_lag_minutes=lag,scenario=scenario,variant=variant)
                if not row.empty: rows.append([lag,scenario,variant,_fmt(row.iloc[0].rmse)])
    lines+=_table(["延迟","场景","E5 策略","RMSE (%)"],rows)
    rows=[]
    for lag in (0,120):
        for scenario in ("clean","stress"):
            for variant in ("A0_full","A5_no_gate","A7_no_rollback","S0_static","S3_online","S4_shadow"):
                row=_filter(m,"E6_lifecycle",release_lag_minutes=lag,scenario=scenario,variant=variant)
                if not row.empty: rows.append([lag,scenario,variant,_fmt(row.iloc[0].rmse)])
    lines+=_table(["延迟","场景","E6 变体","RMSE (%)"],rows)
    lines += ["历史 E5/E6 是独立协议；不能与 v2 回放直接拼接。E6 S3 在线基线在 4/4 条件点估计低于历史 A0；v2 回放不能据此宣称生命周期普遍收益。", "", "### 3.6 v2 真实工作流回放", ""]
    rows=[]
    for item in replay["rows"]:
        runtime=(item.get("shadow") or {}).get("runtime") or {}; rows.append([item["release_lag_minutes"],item["scenario"],item["seed"],item["action"],_fmt(item.get("final_rmse")),_fmt(item.get("paired_stable_rmse")),_pct(item.get("prediction_availability")),_pct(item.get("test_interval_coverage")),_fmt(runtime.get("candidate_inference_ms_per_row"),3),_fmt(runtime.get("candidate_cpu_ms_per_row"),3),_fmt(runtime.get("process_rss_mb"),1)])
    lines+=_table(["延迟","场景","seed","动作","最终 RMSE","配对稳定 RMSE","可用率","区间覆盖","候选 wall p95 ms/行","候选 CPU p95 ms/行","进程峰值 RSS MB"],rows)
    lines += [f"运行约束是候选推理证据：1 次 warmup、3 次测量、p95；本轮 14/14 运行 wall/CPU 最大 {_fmt(max_wall,6)}/{_fmt(max_cpu,6)} ms/行，均低于 5 ms/行；进程峰值 RSS {_fmt(max_rss,1)} MB（阈值 2048 MB），不是候选增量内存。测量排除拟合、冷 E3 和 LLM；无候选/无影子时显示 —。真实人工审批仍未实现。", "", "### 3.7 E1 与合成消融", ""]
    rows=[]
    for row in data["e1"]["summary"]: rows.append([row["method"],_pct(row["exact_set_match"]),_pct(row["f1"]),_pct(row["incompatible_rejection_rate"])])
    lines+=_table(["E1 方法","精确集合","F1","不兼容拒绝"],rows)
    rows=[]
    for row in data["synthetic"]["summary"]:
        if row["split"]=="holdout": rows.append([row["variant"],_pct(row["task_success_rate"]),_pct(row["unsafe_action_rate"]),_pct(row["prediction_available_rate"])])
    lines+=_table(["合成变体","任务成功","不安全动作","可用率"],rows)
    lines += ["A9 只规划、没有下游；任务成功为 —，不是 0%。合成成功是动作/契约指标，不是工业预测精度。", "", "## 4. 统计、物理与数据完整性", "", "- 7 天时间块、按 fold 分层配对 Bootstrap（1,000 次）；重复种子/同机制子配置在同一目标时间先平均 SSE，不当作独立观测。", "- Holm 按组件/延迟/条件分组，不是全局多重比较；折 2 独立 holdout 统计另存。", "- 逐行导出与原始汇总核对：`prediction_audit.csv`；历史 E2 198 个可用运行、v2 迁移 864/864、缺失 3,600/3,600 个运行通过；T0 在 0 标签预算不可用，显示 —。", "- 物理范围按项目目标 Si 0–5% 审计；原始基线越界保留计数，v2 工作流稳定输出物理投影。", "- MICE 与 KNN 均为固定插补基线；A0 的动作集不包含 MICE，不能把 MICE 作为 A0 已选择动作。", "", "## 5. 图表索引", ""]
    for item in figures:
        lines += [f"### {item['title']}", "", item["caption"], "", f"![{item['title']}](figures/{item['key']}.png)", "", f"[PNG](figures/{item['key']}.png) · [SVG](figures/{item['key']}.svg) · [PDF](figures/{item['key']}.pdf)", ""]
    lines += ["## 6. 产物与复现", "", "- [离线图集 HTML](figures/FIGURE_GALLERY.html) / [13 图合并 PDF](figures/FIGURES.pdf) / [原稿 Table 1–6](TABLES.md)", "- [标准化性能表](performance_metrics.csv) / [实测-预测样本](observed_vs_predicted.csv.gz) / [holdout 统计](holdout_statistics.csv) / [逐行核对](prediction_audit.csv) / [运行约束审计](runtime_audit.csv)", "- [v2 迁移逐行预测](../agentic_v2/agentic_transfer_predictions.csv.gz) / [v2 缺失逐行预测](../agentic_v2/agentic_missing_predictions.csv.gz) / [v2 回放逐行预测](../agentic_v2/p3_real_predictions.csv.gz)", "- [历史 E2 全量逐行预测](historical_e2_test_predictions.csv.gz) / [历史 E3 代表场景](historical_e3_representative.csv.gz) / [历史 E6 代表场景](historical_e6_representative.csv.gz)", "- [历史 Phase 1 基线](../phase1/test_predictions.csv) / [E1 检索结果](../agentic_v2/e1/e1_results.json) / [历史 E2 汇总](../phase2/e2_results.json) / [历史 E3 全量](../phase3/e3_test_predictions.csv.gz) / [历史 E4 诊断](../phase4/e4_diagnosis_predictions.csv.gz) / [历史 E5 全量](../phase5/e5_predictions.csv.gz) / [历史 E6 生命周期全量](../phase6/e6_lifecycle_predictions.csv.gz)", "- 标准化样本为代表场景；完整 v2 迁移/缺失/回放与历史 E2–E6 原始文件见上列链接。E1 是检索任务，没有数值预测。", "- [原稿交叉审查](../RESEARCH_AUDIT.md) / [v2 框架报告](../agentic_v2/AGENTIC_V2_REPORT.md)", "", "```bash", "python run.py agentic-real", "python run.py agentic-replay", "python run.py agentic-evaluate", "python -m pytest -q -o addopts=''", "```", "", "## 7. 仍未完成与下一步", "", "1. ZJU 外部验证仍阻塞：目标单位、共享特征/测点、传感器时间、标签发布、时区和预测时域未满足；不训练、不合并。", "2. 真实故障/专家标注、生产人工审批、跨设备/跨工艺实验仍缺失；不能声称现场安全或泛化。", "3. v2 A0 与 KNN/直传在 holdout 并列是当前结果，不应包装成普遍增益；下一步应在独立设备/工艺和更强风险基准上验证。", ""]
    (output / "PERFORMANCE_REPORT.md").write_text("\n".join(lines),encoding="utf-8")


def write_tables(output: Path, data: dict[str,Any]) -> None:
    lines=["# 原稿 Table 1–6：研究映射、数据、能力、基线与证据", "", "这些表是原稿 §10 的交付映射；表中“支持”不等于现场或跨设备验证。", "", "## Table 1. 研究问题、能力模块与贡献", ""]
    lines += _table(["研究问题","能力模块","可否定假设","当前证据与边界"],[["RQ1 模型/算子理解与迁移","Model Understanding / Transfer / Registry","H1–H2","E1 检索 M4=M5；v2 迁移 A0=T1，T0 在有标签条件显著更差；无跨设备"],["RQ2 缺失/异构适配","Adaptation / feature knowledge / rejection","H3–H4","E3 M7 有限输出=KNN；v2 20% 补齐；拒绝风险有反例"],["RQ3 可验证智能","Diagnosis / Evaluation / operators","H5–H6","E4 D3 受控 F1 约 .563；U3 压力覆盖低于 90%；无真实故障标签"],["RQ4 受约束生命周期","Lifecycle / independent admission / rollback","H7–H8","独立门控新增运行约束；E5/E6 S3 强；v2 10 keep/4 rollback，非现场部署"]])
    lines += ["## Table 2. 数据集、变量与标签可用性", ""]
    lines += _table(["数据","范围/用途","时间与标签","当前状态"],[["Mendeley","单资产高炉；16,585 个共用目标；59 个特征，必需特征 57/59 单位已知","60 分钟预测；0/120 分钟标签延迟均为假设；历史 70/15/15 与 v2 四分/三折分别标注","已运行 E1–E6、P3、v2；不是跨设备/跨工艺"],["ZJU","另一公开高炉数据；4,388 行；仅原始审计","目标种类已识别为 Si；单位、共享测点、传感器时间、标签发布、时区、时域未验证","外部验证阻塞；未训练、未合并"],["合成领域","blast_like / fermentation_like；10 场景×3 种子×10 基础变体=600；另 20 次 holdout A0_optimized，共 620","人工契约与已知动作真值","仅机制/动作测试，不是工业预测性能"]])
    lines += ["## Table 3. 模型/算子能力画像字段", ""]
    lines += _table(["字段组","实现","验证/边界"],[["身份与接口","model_id、version、model_type、target、unit、horizon、feature_set","Registry 兼容性检查；单位未知字段不自动通过"],["依赖与语义","feature_names、feature_units、feature_semantics、process groups","Mendeley `latest__R`/`mean6h__R` 单位未知；不伪造"],["域与授权","training_domain、applicability_domain、asset_id、process、authorization","不同资产/工艺未经授权拒绝；外部就绪另行门控"],["能力与约束","transfer_capability、capability_evidence、runtime、constraints","能力声明不等于实测泛化；运行约束新增 p95 wall/CPU/RSS"]])
    lines += ["## Table 4. 迁移与缺失适应基线", ""]
    lines += _table(["组件","固定/强基线","自适应/消融","别名与边界"],[["迁移","T0 从头、T1 直传、T2 微调、T3 对齐、T4 CORAL","legacy A0、A0_conservative、A0_optimized、A1、A3、A8","A3 固定直传；v2 A0 优化与 T1 在 holdout 并列"],["缺失","M1 Median、M2 KNN、M3_mice（原 E3 MICE）","A0、A2 无特征知识、A4 固定 Median、A8 规则","M3_label_history 是旧 E6 别名，不是 MICE；A0 不选择 MICE"],["生命周期","S0 静态、S3 在线、S4 影子、S5 门控","A0、A5 无门控、A7 无回退、A8 规则","历史 E6 A0、v2 反馈 A0、P3 真实策略分开报告"]])
    lines += ["## Table 5. 综合实验结果", ""]
    lines += _table(["实验","主要结果","不可声称"],[["E1","M4/M5 检索精确集合/F1/拒绝均 1.0；M1 0.1/0.233/0.3","不归因于 LLM；无独立专家标注"],["E2/v2 迁移","A0 与 T1 holdout 30/30 并列；相对 T0 8/8 有标签条件显著","无跨设备迁移；T0 0% 不可用"],["E3/v2 缺失","历史 M7 有限输出=KNN，656,832 对差为 0；v2 A0 与 KNN holdout 120/120 并列","拒绝风险不普遍更好；全折局部显著不等于独立 holdout 收益"],["E4","D3 F1 .5632/.5636；U3 clean 覆盖 .9289/.9333，stress .8581/.8550","诊断真值为受控事件；压力覆盖低于 90%"],["E5/E6","S3 在线在历史 4/4 条件低于 A0；S5 低于 S4 但通常不优于 S0","不能声称 A0 普遍最优或现场安全"],["v2 回放","14 次：10 keep/4 rollback；最终 RMSE 未优于稳定基线；运行阈值均通过","不是开发反馈策略已回放；无真实人工审批"]])
    lines += ["## Table 6. 消融、泛化与效率", ""]
    rows=[]
    for row in data["synthetic"]["summary"]:
        if row["split"]=="holdout": rows.append([row["variant"],_pct(row["task_success_rate"]),_pct(row["unsafe_action_rate"]),_pct(row["prediction_available_rate"])])
    lines += _table(["合成变体","任务成功","不安全动作","下游可用率"],rows)
    runtime_values=[(row.get("shadow") or {}).get("runtime") or {} for row in data["replay_json"]["rows"]]
    max_rss=max((item.get("process_rss_mb") for item in runtime_values if item.get("process_rss_mb") is not None),default=None)
    lines += [f"A9 为 N/A，不是 0%；A8 为强规则，E6 历史 A8 是规则代理，不是字面 LLM。E6 历史算子成本与 v2 候选运行门控分开；后者本轮 14/14 低于 5 ms/行，进程峰值 RSS {_fmt(max_rss,1)} MB（非候选独占）。", "", "来源：[性能报告](PERFORMANCE_REPORT.md)、[标准化指标](performance_metrics.csv)、[holdout 统计](holdout_statistics.csv)、[运行约束](runtime_audit.csv)、[历史 E6](../phase6/e6_results.json)、[v2 聚焦](../agentic_v2/agentic_real_focused_results.json)、[v2 回放](../agentic_v2/agentic_real_replay_results.json)。", ""]
    (output / "TABLES.md").write_text("\n".join(lines),encoding="utf-8")
