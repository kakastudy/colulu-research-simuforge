# Agentic Soft Sensing 2.1：反馈闭环、稳定回退与影子优先准入

## 目标

在原研发方案的 Observe → Understand → Diagnose → Plan → Execute → Evaluate → Accept/Reject → Deploy/Monitor → Feedback & Knowledge Update 闭环基础上，补齐 2.0 中的三项执行缺口：多轮反馈、失败经验持久化、先影子再准入。默认离线；不把仿真、同资产时间折或字面 LLM 算子任务当作现场/跨设备收益。

## 实现

- `discovery/feedback.py`：训练集时间 OOF 残差、残差特征排序、F0 原始排序对照、F1 特征修订、F2 OOF 残差混合、F3 失败后扩展、4 块稳定性门控、稳定固定回退 B1。
- `discovery/feedback_workflow.py`：基于 2.0 `DiscoveryWorkflow` 的反馈角色图；独立 validator 强制最后，失败后保持基线。
- `discovery/knowledge.py`：版本化知识事件、按资产/延迟/折/候选去重、时间过滤、重复失败特征降权；独立 validator 拒绝也回写，holdout 不进入知识库。
- `discovery/admission.py`：shadow-first 运行准入。候选先影子收集 20 个已发布配对样本，改善 ≥1% 才可准入；退化 >10% 拒绝/回退。同一行标签禁止使用。
- `discovery/data_isolation.py`：先只读取时间戳元数据确定原 70% 边界，再只读取开发行的 Si/过程值；外层 Si 值不物化。
- `discovery/evolution.py`：真实嵌套与合成反馈/运行实验、A0/A8/A7 对照、逐目标预测、7 天配对块统计、能力资产与 SHA。
- `discovery/evolution_viz.py` / `evolution_report.py`：6 张 300 dpi PNG、可编辑 SVG/PDF、离线 HTML 图集、中文证据报告。

## 真实协议

- Mendeley 单资产；共同目标 16585，开发 11609，截止 `2015-04-03 22:20:00`；外层验证/最终测试 2488/2488 封存。
- 两个扩展折：`.50/.65/.80` 和 `.65/.80/1.00`；holdout 不重叠，模型/特征选择只用训练/内层验证。
- 标签延迟假设 0/120 分钟；不是现场发布时间事实。
- B0：原 2.0 聚合最强固定基线。B1：仅在内层 4/4 时间块均优于历史 PLS 且改善 ≥0.5% 时替代 PLS；否则保留 PLS。该规则由初始诊断的内层块不稳定性驱动。
- F3：反馈候选必须相对 B1 改善 ≥0.5% 且 4 块至少赢 3 块；否则回退 B1。独立门控最多 `shadow_only`，不授权生产部署。
- A0/A8/A7 跑 42/43/44；图与配对统计使用 seed 42 代表，三种子平均另报。A0 是 2.0 原架构/固定门控重建，不是已优化反馈策略的真实回放。F0/F1/F2/F3 为消融对照，不把种子当独立设备。
- 初始诊断保存在 `reports/upgrade_2_0/evolution_initial/`。稳定回退策略修订后复用同一嵌套 holdout 做探索性对照；不是独立确认。外层验证/最终测试未重新打开。

## 主要结论与负结果

- 真实 F3 可在部分折选择反馈候选，但相对历史 PLS 接近并列；相对 F0 原始排序仍更差，不能宣称残差排序在真实数据上普遍更好。
- 相对原 A0/B0 的改善主要来自稳定回退修正，而非残差特征本身。A8 固定规则在 fold2 两种延迟下均优于 F3；FLAML 亦在 fold2 更强。
- 合成 `lag_hidden` 上 F1/F3 明显优于 F0，且大幅优于缺失滞后信息的基线；但固定规则仍略强。`missing_sensor` 与 `sensor_noise` 有收益，`clean`、`label_noise`、`regime_change` 保持基线。F2 混合不优于 F1，保留为负结果。
- 真实受控错误更新下，旧 gated 先上线再回退，错误上线比例约 0.0086–0.0126；新 shadow-first 在 4/4 折拒绝，错误上线 0。合成 good_then_bad 证明“好候选准入 + 后续错误回退”路径；不是现场安全证明。
- 名义 95% 区间在真实 holdout 的覆盖不稳定；不能宣称现场置信保证。

## 运行

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MPLCONFIGDIR=/home/user/.cache/agentic_soft_sensing/matplotlib python run.py discovery-feedback --suite all --backend auto
python -m pytest -q
```

默认输出：`reports/upgrade_2_0/evolution/`。历史 `full_matrix/`、旧正式冻结测试、论文与博客不覆盖。外部 AutoML 使用本地 FLAML；默认不调用 LLM 或网络。

## 独立合成种子复核（追加）

```bash
python run.py discovery-confirmation --seeds 201,202,203,204,205 --backend auto
```

- 原三种子 `101/102/103` 与复核五种子不重叠；复核前校验配置、反馈、知识、准入、合成生成器与模型源码的 SHA 与参考运行一致。
- 复核只运行合成反馈与受控运行门控，不访问真实数据、外层验证或最终测试；参考报告只读。
- 输出 `reports/upgrade_2_0/evolution/confirmation/`，包括逐种子 CSV、原/复核汇总、配对差异、2 张 300 dpi 图与独立报告。它不是跨设备、现场或 LLM 收益证据。
- 最新复核保留负结果：`clean` 1/5 非回退；`lag_hidden` F3 对 F0 5/5 胜、对 A8 0/5 胜；`sensor_noise` F3 对 F0 0/5 胜。`wrong` 新门控 5/5 拒绝、错误上线 0；`good_then_bad` 5/5 准入后回退，但坏修订仍有标签延迟窗口。
