# Agentic Soft Sensing 2.0：初始模型研发与安全演进升级报告

> 研究版升级，不是生产部署结论。历史 E4/E6、P3、v2、原研究审查及博客不覆盖。

- 运行时间：`2026-12-15T10:22:11.608761+00:00`
- 实验套件：`all`；编排后端：`auto`（真实运行实际：`langgraph`）；开发模式：`False`
- 升级方案 SHA-256：`be9c3cd1880522179fb491cee8079e123f8b9c33ed3d7f13a4f6533cba7942f1`
- 真实数据：Mendeley 单资产；0/120 分钟标签延迟为显式假设；ZJU 未训练、未合并。
- 默认不调用外部 LLM；LangGraph 只负责本地状态图编排。2.0 E1–E8 与历史 E1–E6 定义不同；历史 E1 是检索，E2 时间迁移，E3 缺失，E4 诊断，E5 生命周期，E6 消融。

## 1. 框架与方法

![2.0 框架](figures/framework.svg)

2.0 将研究对象从模型管理扩展为“软测量能力自主发现、构建、迁移与演进”。核心流程为：任务定义 → 可预测性诊断 → 特征/模型发现 → 能力资产 → 环境适配 → 运行监控与演进 → 独立验证。规划器只提议白名单假设与预算，数值计算由确定性工具执行，独立验证器不能由规划器关闭。

| 模块 | 本轮实现 | 证据边界 |
|---|---|---|
| Predictability Discovery | 训练/验证数据质量、残差时序、动态关联、已知真值仿真 | 关联不是因果；真实低精度原因不等于已证实 |
| Feature / Model Discovery | 因果时滞、滚窗、差分、标签历史、工艺假设；Ridge/PLS/树模型有界搜索 | 只用训练/验证选择；测试不参与研发 |
| Process Knowledge | 压力平衡、温度组、气体/氧气比率；版本化算子与约束 | 关系来自数据字典或假设，未验证工业因果 |
| Capability Asset | Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence | 单资产能力包；不代表跨设备泛化 |
| Adaptation / Runtime | 分层迁移决策、受控漂移、因果回退与门控仿真 | 仅合成/受控；不是现场安全证据 |

## 2. 实验矩阵与执行状态

| 实验 | 本轮执行 | 状态与边界 |
|---|---|---|
| E1 可预测性诊断 | 真实训练/验证诊断；8 类已知真值仿真 | 已执行；仿真准确率不外推到真实故障 |
| E2 自主特征发现 | 真实原始/人工/自动/假设驱动特征对照 | 已执行；训练相关性用于排序，验证选择 |
| E3 自主模型研发 | 固定 PLS/Ridge/Persistence/RF；手工、AutoML 风格有界搜索、Agent 假设驱动 | 已执行；不声称外部 AutoML 或字面 LLM 优势 |
| E4 工艺知识融合 | 已知方程仿真：原始、数据滞后、工艺特征、灰箱；真实工艺特征对照 | 已执行；灰箱仿真是已知真值参考 |
| E5 多阶段与突变 | 合成漂移/恢复与事件检测 | 已执行；未见真实工况/跨设备未验证 |
| E6 能力迁移 | 合成契约层分层决策、缺失插补、目标偏移适配 | 已执行；不等于跨设备或跨工艺迁移 |
| E7 长期运行与安全演进 | 合成延迟标签、在线残差、门控与因果回退 | 已执行；不代表生产部署安全 |
| E8 Agent 贡献消融 | 合成诊断/特征/模型搜索/固定规则对照 | 已执行；固定规则可并列，不能归因于 LLM |

## 3. 真实高炉：E1–E3

### 3.1 固定基线与策略选择

| 标签延迟 | 固定 PLS 验证 RMSE | 固定 PLS 测试 RMSE | 最强固定基线 | 最强固定验证/测试 RMSE | Agent 选择 | Agent 验证 RMSE | Agent 测试 RMSE | 测试 Δ vs PLS | 独立门控 |
|---:|---:|---:|---|---|---|---:|---:|---:|---|
| 0 分钟 | 0.0983 | 0.1523 | `fixed_rf` | 0.0955 / 0.1585 | `model_agent_union_extra_trees` | 0.0943 | 0.1503 | -0.0019 | `shadow_only` |
| 120 分钟 | 0.1013 | 0.1571 | `fixed_rf` | 0.0953 / 0.1894 | `fixed_rf` | 0.0953 | 0.1894 | 0.0323 | `keep_baseline` |

### 3.2 E2 特征发现与 E3 模型研发

| 标签延迟 | E2 最佳特征集 | 特征数 | E2 验证/测试 RMSE | 手工策略 | AutoML 风格策略 | Agent 策略 |
|---:|---|---:|---|---|---|---|
| 0 分钟 | `feature_base_ridge10` | 59 | 0.0980 / 0.1560 | `model_manual_extra_trees` | `model_manual_extra_trees` | `model_agent_union_extra_trees` |
| 120 分钟 | `feature_sensor_lag_ridge10` | 71 | 0.1010 / 0.1690 | `fixed_rf` | `fixed_rf` | `fixed_rf` |

![真实策略对照](figures/real_comparison.png)

**正负结果必须一起读：**0 分钟 Agent 测试 RMSE 0.1503、R² 0.6044；固定 PLS 0.1523/0.5941，Agent 优于固定 PLS，但手工/AutoML 风格对照更优（0.1488）。120 分钟 Agent 测试 RMSE 0.1894、R² 0.3722；固定 PLS 0.1571/0.5680，Agent 劣于固定 PLS，与手工/AutoML 风格对照并列（0.1894）；验证集最强固定基线为 `fixed_rf`，研发门控保持该基线。这是当前时间外切分的结果；验证/测试分布不稳定时不据测试反向重选，也不声称普遍收益。

固定 PLS 为历史 70/15/15 协议参考；研发门控同时与验证集上最强的固定基线比较，若改善不足 0.5% 则保持该固定基线。新模型只用训练集拟合，验证集选择，最终测试只评价冻结候选。AutoML 风格指本项目内的有界 scikit-learn 搜索，不是外部 AutoML 产品。Agent 为确定性假设驱动；未运行字面 LLM 时，不能把任何差异归因于 LLM。

### 3.3 可预测性诊断（训练/验证）

| 标签延迟 | 残差 lag1 自相关 | 主要假设 | 质量告警 |
|---:|---:|---|---|
| 0 分钟 | -0.2059 | H_label_dynamics, H_sensor_lag, H_sensor_rolling, H_process_knowledge | residual_temporal_structure |
| 120 分钟 | 0.2068 | H_label_dynamics, H_sensor_lag, H_sensor_rolling, H_process_knowledge | residual_temporal_structure |

诊断使用训练/验证证据，不读取最终测试标签。残差自相关、特征关联和工艺关系只形成可检验假设；不能据此断言工业低精度的唯一原因。真实工艺特征组在固定 Ridge 下未优于基础特征；压力平衡残差有效行 14097，中位绝对残差 0.0000，超阈值率 0.0000。这不证明工艺特征能提高预测或已验证工业因果。

## 4. 已知真值与受控仿真

E1 共 24 次（holdout 种子 101/102/103）：主要原因准确率 1.0000，原因召回 1.0000，误报率 0.0000。这些指标只适用于本项目定义的已知扰动。

![E1 已知真值诊断](figures/synthetic_diagnosis.png)

| E1 场景 | 主要原因准确率 | 基线测试 RMSE | 干预测试 RMSE |
|---|---:|---:|---:|
| `clean` | 1.0000 | 0.0780 | 0.0780 |
| `lag_hidden` | 1.0000 | 0.7481 | 0.0780 |
| `missing_sensor` | 1.0000 | 0.4630 | 0.4116 |
| `sensor_noise` | 1.0000 | 0.5056 | 0.4569 |
| `label_noise` | 1.0000 | 0.8832 | 0.8832 |
| `time_misalignment` | 1.0000 | 0.0782 | 0.0782 |
| `latent_unobserved` | 1.0000 | 2.8385 | 2.8385 |
| `regime_change` | 1.0000 | 1.6048 | 1.6048 |

### 4.1 E4 工艺知识融合

| 方法 | 测试 RMSE（均值） | 解释 |
|---|---:|---|
| 原始当前变量 | 0.9227 | 不含已知滞后 |
| 数据驱动滞后 | 0.0782 | 线性模型可自行学习滞后关系 |
| 工艺关系特征 | 0.0780 | 已知 x1+x2 关系 |
| 灰箱已知方程 | 0.0778 | 仿真 oracle，不是工业机理验证 |

### 4.2 E5/E7 动态运行与安全回退

| 方法 | RMSE 均值 | 事件 F1 | 检测延迟（行） | 回退成功 |
|---|---:|---:|---:|---:|
| 静态 | 0.6065 | — | — | — |
| 在线残差 | 0.2083 | — | — | — |
| 门控 | 0.5952 | 0.9515 | 6.6667 | 3/3 |

| E5 路由方法 | 测试 RMSE 均值 | 说明 |
|---|---:|---|
| 全局模型 | 0.4038 | 单一模型 |
| 固定多模型 oracle | 0.0802 | 使用已知仿真工况 |
| 动态路由 | 0.0805 | 可观测合成状态信号，非现场工况标签 |

在线残差与门控是不同目标的对照；门控的价值是受控回退路径，不是普遍预测精度优势。

### 4.3 E6 迁移层级与 E8 消融

E6 在合成契约上验证 Direct Transfer、Input Adaptation、Feature Reconstruction、Model Adaptation、Model Reconstruction 与拒绝路径；跨设备授权缺失时拒绝。E8 比较完整确定性 Agent、固定规则、无诊断、无特征发现、无模型搜索、无工艺知识、无迁移规划、无验证器和无 Agent；固定规则并列时不能归因于 Agent 或 LLM。

| E6 场景 | 动作 |
|---|---|
| `identical` | `direct_transfer` |
| `imputable` | `input_adaptation` |
| `reconstructable` | `feature_reconstruction` |
| `target_labels` | `model_adaptation` |
| `rebuild` | `model_reconstruction` |
| `cross_asset_blocked` | `reject_fallback` |

| E6 方法 | 测试 RMSE 均值 |
|---|---:|
| 直传 | 0.0762 |
| 缺失插补 | 0.2298 |
| 偏移直传 | 0.3591 |
| 偏移适配 | 0.0762 |
| 从头训练 | 0.0766 |

| E8 变体 | 测试 RMSE 均值 |
|---|---:|
| `A0_full_agent` | 0.0780 |
| `A1_no_diagnosis` | 0.7481 |
| `A2_no_feature_discovery` | 0.7481 |
| `A3_no_model_search` | 0.0780 |
| `A4_no_process_knowledge` | 0.0782 |
| `A4_full_process_knowledge` | 0.0780 |
| `A6_no_transfer_planning` | 0.3591 |
| `A6_full_transfer_planning` | 0.0762 |
| `A8_fixed_rules` | 0.0780 |
| `A9_no_agent` | 0.7481 |

A4 的无/有工艺知识比较来自独立的已知方程场景；均值略有改善不代表每个种子都改善，不能据此声称工业因果。A6 的无/有迁移规划比较来自受控目标偏移。A5 无验证器仅在沙箱中注入越界候选：完整门控拒绝，绕过门控会产生不安全动作；该变体不允许部署。

## 5. 证据边界与下一步

- 真实结果只覆盖 Mendeley 单资产时间外切分；不证明跨设备、跨工艺、现场安全或 LLM 收益。
- 0/120 分钟标签延迟是显式假设，不是现场发布时间；ZJU 仍未训练或合并。
- 真实候选只在验证集选择；最终测试只评价冻结候选。重复种子不等于独立设备。
- 初始模型研发验收未达成：当前 Agent 未证明优于手工/AutoML 风格对照，也未证明等性能更低成本；这不排除 0 分钟相对历史 PLS 的局部改善。
- 独立门控在研发阶段最多给出 `shadow_only`；未授权生产部署。
- 下一步优先补独立时间段/外部资产、真实故障与专家标签、真实审批、运行资源与长期回退证据。

## 6. 复现与产物

```bash
python run.py discovery --suite all --backend auto
python run.py discovery --suite real --dev-only --backend local --output /home/user/.cache/agentic_soft_sensing/discovery_real_dev
python run.py discovery --suite synthetic --backend langgraph --output /home/user/.cache/agentic_soft_sensing/discovery_synthetic_dev
python -m pytest -q -o addopts=''
```

- `candidates.csv`：训练/验证候选与预算；测试列只对冻结候选填写。
- `test_metrics.csv` / `test_predictions.csv.gz`：独立测试指标与逐行预测。
- `diagnostics.json` / `feature_registry.json` / `capability_assets.json`：诊断、版本化算子、能力包。
- `simulation_results.json`：E1/E4–E8 合成与受控结果。
- `trace.jsonl` / `manifest.json`：角色轨迹、数据/源码哈希、环境与协议。
- `validation_audit.json`（若存在）：冻结测试候选、实际后端、PLS 复现与模型工件哈希的额外核查。

历史报告保留；本轮新增 `reports/upgrade_2_0/`，不覆盖旧证据。
