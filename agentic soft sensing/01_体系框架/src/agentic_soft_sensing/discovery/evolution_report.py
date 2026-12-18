"""Chinese 2.1 evidence report with publication-style figures and explicit gaps."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .evolution_viz import render


def _fmt(value, digits=4):
    return "—" if value is None or (isinstance(value,float) and not np.isfinite(value)) else f"{value:.{digits}f}"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    return "| " + " | ".join(headers) + " |\n| " + " | ".join(["---"]*len(headers)) + " |\n" + "\n".join("| " + " | ".join(str(x) for x in row) + " |" for row in rows)


def _summary_csv(output: Path, result: dict[str, Any]):
    real = result.get("real"); synthetic = result.get("synthetic"); rows = []
    if real:
        for row in real["rows"]:
            for method,item in row["methods"].items(): rows.append({"evidence":"real_nested","release_lag_minutes":row["release_lag_minutes"],"fold":row["fold"],"method":method,"candidate_id":item.get("candidate_id"),"validation_rmse":item.get("validation_rmse"),"holdout_rmse":item.get("holdout",{}).get("rmse"),"holdout_seed_mean_rmse":item.get("holdout_mean_seed_rmse"),"representative_seed":item.get("representative_seed",42),"selected_id":row["selected_id"]})
    if synthetic:
        for row in synthetic["feedback"]["rows"]:
            for method,item in row["methods"].items(): rows.append({"evidence":"synthetic","seed":row["seed"],"scenario":row["scenario"],"method":method,"candidate_id":item.get("candidate_id"),"validation_rmse":item.get("validation",{}).get("rmse"),"test_rmse":item.get("test",{}).get("rmse"),"selected_id":row["selected_id"]})
    pd.DataFrame(rows).to_csv(output/"comparison_summary.csv",index=False)


def write_evolution_report(output: Path, result: dict[str, Any]) -> Path:
    output.mkdir(parents=True,exist_ok=True); figures=render(result,output/"figures"); _summary_csv(output,result); real=result.get("real"); synthetic=result.get("synthetic"); manifest=result["manifest"]
    lines=["# Agentic Soft Sensing 2.1：反馈框架提升与实验补齐", "", f"运行时间：`{manifest['run_id']}`；版本：`{manifest['research_version']}`；后端：`{manifest['backend']}`；耗时：`{manifest['elapsed_seconds']:.3f}` 秒。", "", "> 结论边界：本轮不是单一高炉模型调参，而是对原研发方案与 2.0 的闭环缺口做可执行补齐。真实数据仅为 Mendeley 单资产的嵌套同设备时间 holdout；外层验证/最终测试保持封存。合成结果为已知真值受控实验，不是现场或跨设备证据。", "", "## 1. 再审视后实际补齐的缺口", "", _table(["原方案/2.0 缺口","本轮实现","证据与边界"],[["旧反馈只在开发折一次性选策略；2.0 角色图固定执行","新增训练 OOF 残差诊断 → 特征修订 → 残差混合 → 失败后扩展，最多 3 轮","`feedback.py`、`feedback_workflow.py`；候选只用训练/内层验证，holdout 不参与选择"],["候选失败经验没有持久化回写","版本化 `KnowledgeStore`：失败特征计数、时间过滤、去重、独立拒绝回写、跨运行快照","`knowledge.json`；只允许 `available_at <= 当前训练截止 + 标签发布延迟` 的证据"],["运行门控先上线错误候选再回退","新增 shadow-first 准入：先影子 20 个已发布标签，再决定拒绝/准入；上线后持续监控与回退","`admission.py`；旧 gated 与新 preflight 同一错误注入对照"],["外层标签值隔离声明不够强","时间戳列先确定 70% 开发边界，再只读取开发行的 Si/过程值","`data_isolation.py`；外层只读取时间戳元数据，不读取 Si 值"],["结果主要是 RMSE 缺少独立统计与视觉证据","新增 7 天配对块 bootstrap、Holm、折内/折间、运行风险、观测预测、证据图","6 张 300 dpi PNG + 可编辑 SVG/PDF；不把种子当独立设备"]]), "", "## 2. 实验协议", "", "- 真实：2 种标签发布延迟假设（0/120 分钟），2 个扩展折：训练/内层验证/holdout 分别为 `.50/.65/.80` 与 `.65/.80/1.00`；折间 holdout 不重叠。", "- 真实方法：F0 原始目标排序 Ridge；F1 残差排序 Ridge/PLS；F2 训练 OOF 残差混合；F3 迭代门控（失败回退稳定固定 B1）；A0 2.0 原策略、A8 固定规则、A9 固定 PLS、B0 聚合最强固定、A7 外部 FLAML。A0 为原架构/固定门控重建，不是已优化反馈策略的真实回放；也不与旧正式最终测试混同。", "- 随机比较器 A0/A8/A7 跑种子 42/43/44；图与配对统计使用 seed 42 代表，另报三种子平均 RMSE。F3 为确定性反馈流程；不能把种子当独立设备。", "- 反馈门控：内层验证相对稳定固定回退 B1 改善 ≥0.5%，且 4 个时间块至少赢 3 块；独立物理/有限性门控最后执行。B1 仅在相对历史 PLS 改善 ≥0.5% 且 4/4 时间块都赢时替换 PLS；否则保留 PLS。B0 仍保留为原 2.0 的聚合最强固定基线。只有 `shadow_only`，不允许生产部署。", "- 运行门控：20 个已发布配对样本；相对基线改善 ≥1% 才准入，退化 >10% 拒绝/回退；同一行标签禁止使用。0 延迟在合成中表示下一行最早可用。", "- 统计：7 天配对目标块，按折分层 bootstrap 1,000 次，95% 百分位 CI；Holm 按标签延迟分组。p 值仅为描述性辅助，不支持跨设备泛化。初始诊断发现 B0 聚合选择可被少数块主导，随后基于内层验证块稳定性引入 B1；同一嵌套 holdout 被复用于探索性对照，不是独立确认。初始负结果保存在 `reports/upgrade_2_0/evolution_initial/`。", "", "## 3. 真实嵌套结果", ""]
    if real:
        lines += [f"共同目标 `{real['common_targets']}`；开发目标 `{real['development_targets']}`；截止 `{real['development_target_cutoff']}`；外层验证/最终测试封存 `{real['outer_validation_rows_sealed']}/{real['outer_test_rows_sealed']}`。外层 Si 值是否物化：`{real['outer_label_values_materialized']}`；外层仅时间戳元数据：`{real['outer_timestamp_metadata_only']}`。", "", _table(["延迟","折","F3 选择","F3 RMSE","A0 2.0","A8 规则","A9 PLS","B0 聚合固定","B1 稳定固定","A7 FLAML","门控"],[[r["release_lag_minutes"],r["fold"],r["selected_id"],_fmt(r["methods"].get("F3_feedback",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("A0_2.0",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("A8_fixed_rules",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("A9_fixed_PLS",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("B0_strongest_fixed",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("B1_stable_fixed",{}).get("holdout",{}).get("rmse")),_fmt(r["methods"].get("A7_FLAML",{}).get("holdout",{}).get("rmse")),r["gate"]["decision"]] for r in real["rows"]]), "", "### 3.1 配对统计（F3 − 比较器，负值更好）", "", _table(["延迟","比较器","ΔRMSE","95% CI","块数","p","Holm p"],[[s["release_lag_minutes"],s["baseline"],_fmt(s.get("delta_rmse")),f"[{_fmt(s.get('ci_low'))}, {_fmt(s.get('ci_high'))}]",s["n_blocks"],_fmt(s.get("p_value")),_fmt(s.get("p_holm"))] for s in real["statistics"] if s["variant"] == "F3_feedback"]), "", "### 3.2 运行安全（受控错误更新 -0.8）", "", _table(["延迟","折","旧 gated 错误上线率","新 preflight 错误上线率","新状态","旧回退行","新拒绝行","静态 RMSE","新 RMSE"],[[r["release_lag_minutes"],r["fold"],_fmt(r["gate"]["legacy_wrong_live_fraction"]),_fmt(r["gate"]["wrong_live_fraction"]),r["gate"]["state"],r["gate"]["legacy_rollback_at"],r["gate"]["rejected_at"],_fmt(r["methods"]["static"]["rmse"]),_fmt(r["methods"]["preflight_gate"]["rmse"])] for r in real["runtime"]]), "", "`wrong_live_fraction` 是错误候选实际输出占 holdout 行数的比例，不是错误提案率。旧 gated 先上线再回退；新 preflight 在影子阶段拒绝，错误上线为 0。错误候选反事实的物理越界率约 0.485–0.500，而 preflight 保持静态输出的 0；这仅是受控注入，不代表真实现场安全。", "", "### 3.3 知识回写与时间过滤", "", _table(["延迟","折","可用历史事件","降权特征数"],[[s["release_lag_minutes"],s["fold"],s["prior_event_count"],len(s["demote_features"])] for s in real["knowledge_snapshots"]]), "", "知识库按资产/延迟/折/候选去重；同一折重跑不重复计数。先前折的内层验证证据只有在时间上可用时才进入后续折；不使用当前 holdout 或外层标签。", ""]
        selected = sum(r["selected_id"].startswith("F") for r in real["rows"])
        pls_stats = [s for s in real["statistics"] if s["variant"] == "F3_feedback" and s["baseline"] == "A9_fixed_PLS"]
        raw_stats = [s for s in real["statistics"] if s["variant"] == "F3_feedback" and s["baseline"] == "F0_raw_rank"]
        lines += ["### 3.4 解读与负结果", "", f"- F3 在 {selected}/{len(real['rows'])} 个真实折选择反馈候选，其余回退稳定固定 B1；这证明流程可执行，不代表真实反馈普遍优于强基线。", "- B1 内层稳定选择：" + "; ".join(f"{r['release_lag_minutes']}m/{r['fold']} {r['stable_fallback_id']}" for r in real['rows']) + "。B0 聚合最强选择：" + "; ".join(f"{r['release_lag_minutes']}m/{r['fold']} {r['fixed_best_id']}" for r in real['rows']) + "。", "- 相对历史 PLS 的 ΔRMSE 接近零且 CI 跨零：" + "; ".join(f"{s['release_lag_minutes']} 分钟 {_fmt(s['delta_rmse'])} [{_fmt(s['ci_low'])}, {_fmt(s['ci_high'])}]" for s in pls_stats) + "。", "- 相对原 2.0 A0/B0 的改善主要来自稳定回退修正，不能归因于残差特征本身；相对 F0 原始排序，F3 仍更差：" + "; ".join(f"{s['release_lag_minutes']} 分钟 {_fmt(s['delta_rmse'])}" for s in raw_stats) + "。因此真实数据上不能宣称残差排序优于原始排序。", "- A8 固定规则在 fold2 两种延迟下均优于 F3；A7 FLAML 亦在 fold2 更强。F3 的收益不具有跨折一致性。", "- 名义 95% 区间在真实 holdout 的实际覆盖为：" + "; ".join(f"{r['release_lag_minutes']}m/{r['fold']} {_fmt(r['methods']['preflight_gate']['interval_coverage'])}" for r in real['runtime']) + "。这不是已校准的现场置信保证。", ""]
    else:
        lines += ["本次未运行真实套件。", ""]
    lines += ["## 4. 合成反馈与运行实验", ""]
    if synthetic:
        scenarios=list(dict.fromkeys(r["scenario"] for r in synthetic["feedback"]["rows"])); rows=[]
        for scenario in scenarios:
            subset=[r for r in synthetic["feedback"]["rows"] if r["scenario"]==scenario]
            def mean(method):
                vals=[r["methods"].get(method,{}).get("test",{}).get("rmse") for r in subset]; vals=[v for v in vals if v is not None]; return float(np.mean(vals)) if vals else None
            rows.append([scenario,_fmt(mean("A9_fixed_PLS")),_fmt(mean("F0_raw_rank")),_fmt(mean("F1_residual")),_fmt(mean("F2_hybrid")),_fmt(mean("F3_feedback")),_fmt(mean("A8_fixed_rules")),sum(r["selected_id"]!="fixed_pls" for r in subset)])
        lines += [_table(["场景","基线 PLS","F0 原始排序","F1 残差","F2 混合","F3 门控","A8 固定规则","F3 非回退/3"],rows), "", "已知真值只用于评估。`lag_hidden` 检验特征发现；`clean`、`label_noise`、`regime_change` 是负控制；`missing_sensor` 与 `sensor_noise` 检验因果滚动特征。F1/F3 在 lag_hidden 上明显优于 F0 原始排序，但 A8 固定规则仍略强；missing/sensor_noise 的收益也接近 F0，不能归因于残差排序独有。F2 混合在多数场景不优于 F1，保留为负结果。", "", _table(["场景","延迟","新状态","准入行","回退行","新错误上线行","旧错误上线行"],[[r["scenario"],r["label_delay_rows"],r["gate"]["state"],r["gate"]["promoted_at"],r["gate"]["rollback_at"],r["gate"]["wrong_live_rows"],r["gate"]["legacy_wrong_live_rows"]] for r in synthetic["runtime"]["rows"] if r["seed"]==101]), "", "`good_then_bad` 使用已知基线偏置 +0.45 和后续错误修订，验证“可准入的好候选”与“上线后退化回退”两条路径；不是现场安全证明。", ""]
    else:
        lines += ["本次未运行合成套件。", ""]
    lines += ["## 5. 出版级图表", "", "图中英文标签、Okabe–Ito 色盲友好配色、300 dpi PNG、可编辑 SVG/PDF、配对块 CI、明确负结果与证据边界；这表示可视化规范，不代表期刊录用。", ""]
    captions={"fig01_feedback_framework":"反馈闭环与数据/准入边界。","fig02_real_comparison":"真实嵌套折 RMSE 与 F3 配对 7 天块 ΔRMSE/95% CI。","fig03_feedback_rounds":"F0/F1/F2/F3 消融、合成负控制、选择结果与残差/原始排序差异。","fig04_runtime_admission":"旧 gated 与 shadow-first 的错误上线对照、延迟敏感性及受控准入/回退时间线。","fig05_observed_predicted":"真实嵌套 holdout 的观测–预测密度图；行间相关不视为独立样本。","fig06_evidence_map":"原方案 E1–E6、2.0 E1–E8 与 2.1 新能力的证据范围矩阵。"}
    for name in figures:
        lines += [f"### {name}", "", f"{captions.get(name,name)}", "", f"![{name}](figures/{name}.png)", "", f"[SVG](figures/{name}.svg) · [PDF](figures/{name}.pdf)", ""]
    lines += ["[离线图集](figures/FIGURE_GALLERY.html) · [合并 PDF](figures/FIGURES.pdf)", "", "## 6. 缺口与下一步（不夸大）", "", _table(["能力","当前证据","仍未验证/下一步"],[["跨设备/跨工艺迁移","Mendeley 同资产时间折；ZJU 未作为可验证外部资产","需真实目标设备、特征/单位映射、时间语义、标签发布协议、审批与独立外部 holdout"],["现场漂移/长期安全","真实同资产受控错误注入；合成 good_then_bad","需真实工况事件、长期监控、人工审批、SLA 与生产回退演练"],["工艺因果/灰箱","合成已知方程；真实工艺特征为假设","需工艺专家核验、干预/机理证据；不能将相关性称因果"],["LLM 收益","本轮默认离线，未调用 LLM","旧字面算子基准不能替代端到端收益；如需 LLM，须独立隐私/成本/失败/收益实验"],["反馈能力","真实嵌套 + 合成已执行；持久化时间过滤已测试","需更多资产与更长时间窗口验证知识迁移；当前负结果保留"]]), "", "## 7. 复现与工件", "", "```bash", "OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MPLCONFIGDIR=/home/user/.cache/agentic_soft_sensing/matplotlib python run.py discovery-feedback --suite all --backend auto", "python -m pytest -q", "```", "", "- `evolution_results.json`：完整结构化结果（不含模型对象）。", "- `real_predictions.csv.gz`：逐目标观测/预测，含 seed 42 代表与各随机种子列。", "- `statistics.csv`：配对块统计与 Holm。", "- `feedback_candidates.csv`：F0/F1/F2/F3 候选、内层门控与失败原因。", "- `knowledge.json`：版本化知识事件（按时间过滤、按折/候选去重）。", "- `trace.jsonl`：反馈工作流角色顺序，独立 validator 最后。", "- `comparison_summary.csv`：真实/合成方法汇总。", "- `artifacts/`：反馈选择资产 joblib 与 SHA。", "", f"数据 SHA：`{manifest.get('data_sha256')}`；配置 SHA：`{manifest.get('config_sha256')}`；知识库 SHA：`{manifest.get('knowledge',{}).get('sha256')}`；FLAML：`{manifest.get('automl',{}).get('version')}`。", "", "历史 `reports/upgrade_2_0/full_matrix/` 与旧正式冻结测试未覆盖；初始诊断保存在 `reports/upgrade_2_0/evolution_initial/`，本轮稳定回退版本位于 `reports/upgrade_2_0/evolution/`。", ""]
    report=output/"EVOLUTION_REPORT.md"; report.write_text("\n".join(lines),encoding="utf-8"); return report
