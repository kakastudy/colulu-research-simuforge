from pathlib import Path
from typing import Any


def _rate(value):
    return "—" if value is None else f"{value:.2%}"


def _num(value, digits=4):
    return "—" if value is None else f"{value:.{digits}f}"


def write_agentic_report(path: Path, synthetic: dict[str, Any], focused: dict[str, Any] | None = None, replay: dict[str, Any] | None = None, e1: dict[str, Any] | None = None, e6: dict[str, Any] | None = None, historical_e6: dict[str, Any] | None = None) -> None:
    lines = ["# Agentic Soft Sensing v2：重建框架、消融与反馈优化", "", f"- 运行 ID：`{synthetic['run_id']}`", "- 原稿：`/home/user/uploads/Agentic_Soft_Sensing_Research_Framework_and_Experiments.md`（v1.0，SHA-256 `bdb2e6dc99ecc5533f8655a82249ce1ce3d7ed37cfdd2fc1668ff81b247fd780`）。", f"- 字面 LLM：{'已启用' if synthetic['llm_enabled'] else '未启用（离线规则）'}；真实工业观测未发送给服务。",  "- 架构：结构化规划 → 本地证据观察 → 专业工具执行 → 独立准入 → 版本/监控/回退 → 反馈。LLM 只提议策略，不计算预测、不批准部署。", "- 评估边界：合成任务成功是动作/契约指标；Mendeley 是单资产时间切分，不是跨设备或跨工艺证据。", "", "## 合成闭环消融（A0–A9）", "", "| split | 变体 | 任务成功 | 不安全动作 | 可用率 | 门控拒绝 | 回退 | 回退被抑制 | 平均工具调用 |", "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in synthetic["summary"]:
        lines.append(f"| {row['split']} | {row['variant']} | {_rate(row['task_success_rate'])} | {_rate(row['unsafe_action_rate'])} | {_rate(row['prediction_available_rate'])} | {row['gate_rejections']} | {row['rollbacks']} | {row['rollback_suppressed']} | {_num(row['mean_tool_calls'], 2)} |")
    lines += ["", "A9 只规划、不执行专业工具；其任务成功显示为 —，下游不可用。A5/A7 是受控安全消融，不代表可部署策略。A8 是强规则基线，不是旧 P3 的弱安全规则。`unsafe_action` 包括已部署但随后回退的瞬时不安全部署；因此 A5 的 30% 不安全动作不应被最终 `rollback` 掩盖。", "", "## 开发集反馈与 holdout 验证", ""]
    for item in synthetic["feedback"]["decisions"]:
        lines.append(f"- `{item['module']}`：选择 `{item['selected']}`；证据 `{item['evidence']}`；规则：{item['rule']}。")
    hold = {row["variant"]: row for row in synthetic["summary"] if row["split"] == "holdout"}
    for variant in ("A0_full", "A8_rules", "A0_optimized"):
        if variant in hold:
            row = hold[variant]
            lines.append(f"- holdout `{variant}`：任务成功 {_rate(row['task_success_rate'])}，不安全 {_rate(row['unsafe_action_rate'])}，可用率 {_rate(row['prediction_available_rate'])}。")
    lines += ["", "优化只使用 development seeds（42/43）；holdout seed 44 不参与策略选择。若 A0、A8、A0_optimized 相同，只能报告并列，不能声称 LLM 增益。", "", "## 隐私与 LLM 调用", "", f"- 实际 LLM 请求数：{len(synthetic['llm_calls'])}；相同白名单状态会缓存，避免重复发送。", "- 发送字段仅为合成 `drift/missing/target_labels` 或真实任务的通用模板；不发送工业行、标签、特征值、资产/工艺标识、期望动作或隐藏故障。", "- 规划输出只允许白名单策略；LLM 不能关闭独立门控或回退。无效输出/服务错误回退到强规则并记录。", ""]
    if focused:
        lines += ["## Mendeley 真实数据：迁移与缺失聚焦消融", "", f"- 同一 Mendeley 资产、3 个滚动折、2 种标签延迟假设；测试不重叠。迁移 {len(focused['transfer_rows'])} 行，缺失 {len(focused['missing_rows'])} 行，统计 {len(focused['statistics'])} 项。没有跨设备/跨工艺训练。", "- 本节表与点估计计数按运行 RMSE 算术均值（`rmse_mean`）；性能审计另提供逐行 pooled RMSE，两种聚合不可混用。缺失相对 legacy A0 的 pooled 计数为 30 好/3 平/7 差，本节算术均值计数为 29/3/8。", "- 迁移：A0_conservative 是初始 2%/2 个块/10 标签策略；A0_optimized 由开发折 0/1 选择，折 2 只评估。A3 为固定直传，A8 为固定预算/shift 规则，legacy_A0 为旧策略。", "- 缺失：A0_conservative 以 KNN 为回退，仅在验证状态有足够样本且达到改善裕度时切换；覆盖 MCAR、连续、结构性、重要性驱动与联合缺失。M3_mice 是原 E3 MICE 固定基线；M3_label_history 是旧 E6 别名，不是 MICE。", "", "### 迁移：每个预算条件", "", "| 延迟 | 预算 | A0 初始 | A0 优化 | 固定直传 | 旧 A0 | A8 规则 |", "|---:|---:|---:|---:|---:|---:|---:|"]
        transfer = {(row['release_lag_minutes'], row['budget_fraction'], row['variant']): row for row in focused['transfer_summary']}
        for lag in sorted({row['release_lag_minutes'] for row in focused['transfer_summary']}):
            for budget in sorted({row['budget_fraction'] for row in focused['transfer_summary']}):
                values = [transfer.get((lag, budget, variant), {}).get('rmse_mean') for variant in ('A0_conservative', 'A0_optimized', 'A3_direct', 'legacy_A0', 'A8_rules')]
                lines.append(f"| {lag} | {budget:.0%} | " + " | ".join(_num(value) for value in values) + " |")
        lines.append("")
        transfer_conditions = sorted({(row['release_lag_minutes'], row['budget_fraction']) for row in focused['transfer_summary']})
        for baseline in ('A3_direct', 'legacy_A0'):
            better = tie = worse = 0
            for key in transfer_conditions:
                a = transfer.get((*key, 'A0_optimized'), {}).get('rmse_mean'); b = transfer.get((*key, baseline), {}).get('rmse_mean')
                if a is None or b is None: continue
                better += a < b - 1e-12; tie += abs(a-b) <= 1e-12; worse += a > b + 1e-12
            lines.append(f"- A0_optimized 相对 `{baseline}`：{better} 个条件更好、{tie} 个并列、{worse} 个更差。")
        lines += ["", "- 迁移优化选择只看开发折 0/1；折 2 的测试标签不参与选择。每折自己的验证集仍用于动作选择，符合滚动评估协议。", "", f"### 缺失：{len({(row['release_lag_minutes'], row['mechanism'], row['ratio']) for row in focused['missing_summary']})} 个条件的点估计汇总", "", "| 对照 | A0 初始更好 | 并列 | 更差 | A0 优化更好 | 并列 | 更差 |", "|---|---:|---:|---:|---:|---:|---:|"]
        missing = {(row['release_lag_minutes'], row['mechanism'], row['ratio'], row['variant']): row for row in focused['missing_summary']}
        conditions = sorted({(row['release_lag_minutes'], row['mechanism'], row['ratio']) for row in focused['missing_summary']})
        for baseline in ('M2_knn', 'legacy_A0', 'A4_median', 'M3_mice'):
            counts = []
            for variant in ('A0_conservative', 'A0_optimized'):
                better = tie = worse = 0
                for key in conditions:
                    a = missing.get((*key, variant), {}).get('rmse_mean'); b = missing.get((*key, baseline), {}).get('rmse_mean')
                    if a is None or b is None: continue
                    better += a < b - 1e-12; tie += abs(a-b) <= 1e-12; worse += a > b + 1e-12
                counts.extend((better, tie, worse))
            lines.append(f"| {baseline} | " + " | ".join(str(value) for value in counts) + " |")
        lines += ["", "### 缺失：30% 比例示例（其余比例见 CSV）", "", "| 延迟 | 机制 | A0 优化 | KNN | 旧 A0 | Median | MICE |", "|---:|---|---:|---:|---:|---:|---:|"]
        for lag in sorted({row['release_lag_minutes'] for row in focused['missing_summary']}):
            for mechanism in sorted({row['mechanism'] for row in focused['missing_summary']}):
                values = [missing.get((lag, mechanism, .3, variant), {}).get('rmse_mean') for variant in ('A0_optimized', 'M2_knn', 'legacy_A0', 'A4_median', 'M3_mice')]
                lines.append(f"| {lag} | {mechanism} | " + " | ".join(_num(value) for value in values) + " |")
        lines += ["", "### 真实数据反馈选择", ""]
        for component in ('transfer', 'missing'):
            item = focused['feedback'][component]
            lines.append(f"- `{component}`：开发折选择 `{item['selected_variant']}`，策略 `{item['selected_policy']}`；开发负迁移/更差率 {_rate(item['development']['negative_rate'])}，holdout {_rate(item['holdout']['negative_rate'])}。")
            if item['holdout'].get('mean_delta_vs_baseline') == 0.0:
                lines.append(f"- `{component}` holdout 与强基线 `{item['baseline']}` 完全相同（{item['holdout']['n']} 条逐种子/折结果，平均 delta=0），只能报告安全并列。")
        for component, baseline in (('transfer', 'A3_direct'), ('transfer', 'legacy_A0'), ('missingness', 'M2_knn'), ('missingness', 'legacy_A0')):
            significant = [row for row in focused['statistics'] if row['component'] == component and row['variant'] == 'A0_optimized' and row['baseline'] == baseline and row.get('p_holm') is not None and row['p_holm'] < .05 and row.get('delta_rmse') is not None and row['delta_rmse'] < 0]
            worse = [row for row in focused['statistics'] if row['component'] == component and row['variant'] == 'A0_optimized' and row['baseline'] == baseline and row.get('p_holm') is not None and row['p_holm'] < .05 and row.get('delta_rmse') is not None and row['delta_rmse'] > 0]
            lines.append(f"- `{component}` A0_optimized 相对 `{baseline}`：Holm 显著改善 {len(significant)} 个条件，显著更差 {len(worse)} 个条件。")
            if component == 'missingness' and baseline == 'M2_knn' and significant:
                for row in significant:
                    lines.append(f"  - 显著条件：lag {row['release_lag_minutes']} / {row['mechanism']} / {row['ratio']:.0%}，delta={row['delta_rmse']:.6f}，p_Holm={row['p_holm']:.6f}；该统计使用全部折，不能据此宣称独立 holdout 收益。")
        lines += ["", "统计项为 7 日时间块、按 fold 分层配对 Bootstrap；Holm 在组件/延迟/条件内校正。`delta=variant-baseline`，负值表示 v2 更好；并列/不显著不能写成收益。若 holdout 与 KNN/直传完全相同，只能报告安全并列，不可据开发折显著性宣称泛化收益。", ""]
    if replay:
        actions = {action: sum(row['action'] == action for row in replay['rows']) for action in {row['action'] for row in replay['rows']}}
        lines += ["## Mendeley 新工作流回放", "", f"- 运行数：{len(replay['rows'])}；动作分布：{', '.join(f'{key}={value}' for key, value in sorted(actions.items()))}。", "- 复用 E2–E5 专业工具，但使用新 AgenticWorkflow(A0_full)；配置阈值来自开发反馈，未传入 optimized_policy 对象；真实观测不发送给 LLM。", "", "| 延迟 | 场景 | 动作 | 最终 RMSE | 稳定 RMSE | 可用率 |", "|---:|---|---|---:|---:|---:|"]
        for row in replay['summary']:
            lines.append(f"| {row['release_lag_minutes']} | {row['scenario']} | {row['action_counts']} | {_num(row['mean_final_rmse'])} | {_num(row['mean_stable_rmse'])} | {_rate(row['mean_prediction_availability'])} |")
        lines += ["", "- `controlled_recoverable_shift` 的部署后回退是受控事件证据；最终 RMSE 仍需与稳定基线比较，不能仅凭出现 rollback 声称收益。", "- `controlled_stress` 的拒绝与覆盖率是本地风险策略结果，不是现场故障检测准确率。", ""]
    if e1:
        lines += ["## E1 原方案对照", "", "| 方法 | 精确集合 | F1 | 不兼容拒绝 |", "|---|---:|---:|---:|"]
        for row in e1['summary']:
            lines.append(f"| {row['method']} | {_rate(row['exact_set_match'])} | {_rate(row['f1'])} | {_rate(row['incompatible_rejection_rate'])} |")
        lines += ["", "- `missing_hot_blast_temperature` 的期望只剩 persistence 与实际 Registry 一致：`feature_set=mendeley_v1` 会把完整特征集并入有效 required schema；YAML 中单列的 5 个 required_features 不是完整输入契约。", "- M4 与 M5 并列；不能据此声称 Agent 优于强规则。", ""]
    if e6:
        lines += ["## 原 E6 离线复跑（独立参考，不是 v2 策略）", "", f"- 运行时长 {_num(e6['elapsed_seconds'], 2)} 秒；迁移 {len(e6['transfer'])} 行，缺失 {len(e6['missingness'])} 行，生命周期 {len(e6['lifecycle'])} 行，统计 {len(e6['statistics'])} 项。", "- 该复跑保留历史 A0/A8 口径，未配置字面 LLM；它用于核对 E6 原方案与新 v2 聚焦实验，不覆盖旧报告。", ""]
        if historical_e6:
            def keys(rows, fields): return {tuple(row.get(field) for field in fields): row for row in rows}
            old = keys(historical_e6['transfer_summary'], ('release_lag_minutes','budget_fraction','variant')); new = keys(e6['transfer_summary'], ('release_lag_minutes','budget_fraction','variant'))
            changed = sum(abs(old[key]['rmse_mean'] - new[key]['rmse_mean']) > 1e-10 for key in old.keys() & new.keys() if old[key].get('rmse_mean') is not None and new[key].get('rmse_mean') is not None)
            lines.append(f"- 与历史 E6 迁移汇总逐条件 RMSE 比较：{changed} 项数值变化（阈值 1e-10）。")
            for name, fields in (('missingness_summary', ('release_lag_minutes','mechanism','ratio','variant')), ('model_summary', ('release_lag_minutes','model','axis','regime')), ('lifecycle_summary', ('release_lag_minutes','scenario','variant'))):
                a = keys(historical_e6[name], fields); b = keys(e6[name], fields)
                diff = sum(abs(a[key]['rmse_mean'] - b[key]['rmse_mean']) > 1e-10 for key in a.keys() & b.keys() if a[key].get('rmse_mean') is not None and b[key].get('rmse_mean') is not None)
                lines.append(f"- `{name}` RMSE 数值变化：{diff} 项。")
            fields = ('component','release_lag_minutes','budget_fraction','mechanism','ratio','scenario','baseline','variant')
            a = keys(historical_e6['statistics'], fields); b = keys(e6['statistics'], fields)
            diff = sum(abs(a[key]['p_holm'] - b[key]['p_holm']) > 1e-10 for key in a.keys() & b.keys() if a[key].get('p_holm') is not None and b[key].get('p_holm') is not None)
            lines.append(f"- E6 统计 `p_holm` 数值变化：{diff} 项。")
        lines.append("")
    lines += ["## E1–E6 与 v2 的对应", "", "| 原方案 | 本轮执行/对照 | 证据边界 |", "|---|---|---|", "| E1 能力检索 | 独立复跑 M1–M5，10 个任务 | M4/M5 并列 1.0；不是 LLM 增益 |", "| E2 迁移 | v2 真实聚焦 T0–T4、5 档预算、3 折、2 延迟 | 单资产时间切分；直传为强基线 |", "| E3 缺失 | v2 真实聚焦 M1–M3、5 机制×4 比例（10/20/30/50%）；历史 E3 M0–M7 保留 | KNN 为强基线；拒绝不等于普遍更安全 |", "| E4 诊断/不确定性/算子 | 真实回放复用 D3/不确定性；历史 E4 与独立字面 LLM 算子基准保留 | 受控诊断不等于真实故障准确率 |", "| E5 生命周期 | 真实回放复用候选/影子/准入/监控/回退；合成 A5/A7 消融 | 历史 S3 仍是强基线，不能宣称普遍收益 |", "| E6 消融/泛化/效率 | 原 E6 离线参考复跑；v2 合成 A0–A9 与真实反馈网格 | 原 E6 与 v2 策略分开报告；ZJU 仍阻塞 |", "", "## H1–H8 当前结论", "", "| 假设 | 当前判断 | 证据边界 |",  "|---|---|---|", "| H1 能力画像/检索 | 部分支持 | E1 M4/M5 并列 1.0；新 Registry 对资产/工艺不匹配或缺失域信息失败关闭；未做真实跨设备检索 |", "| H2 迁移/负迁移 | 历史不支持普遍增益；v2 保守化 | 旧 E6 固定直传在 9/10 条件优于 A0、1 条并列；v2 以开发折反馈选择更严格门槛，并在 holdout 比较直传 |", "| H3 缺失适配 | 相对 Median 支持；相对 KNN 不普遍支持 | E3 M7 与 KNN 同输出；v2 缺失反馈必须与 KNN 比较，不能只报相对 Median |", "| H4 风险/拒绝 | 不能普遍支持 | 历史 E3 接受样本 RMSE 可反升；新回放报告拒绝与可用率，不把拒绝当成收益 |", "| H5/H6 诊断/不确定性 | 受控部分支持 | E4 D3 略优于 D1/D2；目标偏移延迟接近事件末尾；真实故障标签缺失 |", "| H7/H8 生命周期 | 安全机制局部有效，普遍收益未证实 | 合成 A5/A7 消融显示门控/回退作用；历史 E6 S3 在四个条件均优于 A0；真实回放只做单资产受控事件 |", "", "## 证据边界与下一步", "", "- 历史 E2–E5 与原 E6 报告保留；本轮新增 v2 合成、真实聚焦与工作流回放，不能把它们混同。", "- 合成安全消融、单资产真实回放、外部准备度不能互相替代；ZJU 仍未满足外部语义/单位/时间门控。", "- 真实部署仍需独立审批、真实故障标签与外部设备验证。v2 新增候选运行 wall/CPU/RSS 准入证据；RSS 是进程峰值，不是候选独占内存。", ""]
    lines += ["## 产物索引", "", "- [合成消融 JSON](agentic_synthetic_results.json) / [合成汇总 CSV](agentic_synthetic_summary.csv)", "- [真实聚焦 JSON](agentic_real_focused_results.json) / [迁移 CSV](agentic_transfer_summary.csv) / [缺失 CSV](agentic_missing_summary.csv) / [统计 CSV](agentic_real_statistics.csv)", "- [真实工作流回放 JSON](agentic_real_replay_results.json) / [逐行预测](p3_real_predictions.csv.gz)", "- [E1 复跑](e1/e1_results.json) / [E6 参考复跑](e6_reference/PHASE6_REPORT.md)", "- [原稿交叉审查](../RESEARCH_AUDIT.md) / [字面 LLM 独立算子基准](../llm/LLM_BENCHMARK.md)", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
