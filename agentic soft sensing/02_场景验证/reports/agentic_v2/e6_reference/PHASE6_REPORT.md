# E6：消融、泛化与效率完成报告

本阶段按原稿 §6.7 实施 A1–A9、滚动时间块、工况代理、缺失机制、目标标签预算、模型家族与成本评估。高炉仍为单设备历史数据；所有缺失与生命周期事件是受控模拟。

## 设计与边界

- 共同目标样本：16585；标签发布延迟假设：0, 120 分钟；种子：42, 43, 44。真实发布时间/时区未知。
- 完整实验耗时 758.19 秒；生命周期 192 次运行，配对统计 186 项。
- 扩展窗口：训练结束比例 0.55, 0.7, 0.85；验证/测试各占全体 7.5%/7.5%；三个测试时间块互不重叠。
- 目标标签预算：0%, 1%, 5%, 10%, 20%；缺失机制：mcar, continuous, structural, importance, joint；比例：10%, 30%, 50%。
- 模型家族：persistence, ridge, pls, svr, random_forest；工况代理为训练集分位数（last_si, latest__Th），不是专家标注工况。
- 统计：7 天时间块、按 fold 分层配对 Bootstrap（1000 次）、Holm 多重比较校正；正差值表示对照 RMSE 高于 A0（A0 更优）。
- A8：可执行的是确定性规划器→固定规则代理；字面 LLM→规则状态为 `not_configured`。A9 只生成计划、不执行专业工具，数值下游标记为不可用。

## A1–A9 模块映射

| 消融 | 被移除模块 | 真实执行位置 | 说明 |
|---|---|---|---|
| A0_full | full | all | Deterministic capability-aware orchestration with numerical tools, independent gate and rollback. |
| A1_no_capability | Model Capability Profile | retrieval + transfer | Remove model capability profile; name/category retrieval and no transfer-tool capability metadata. |
| A2_no_feature_knowledge | Feature/Process Knowledge | missingness | Remove training importance/critical groups; use only global missing-fraction buckets for policy selection. |
| A3_no_transfer_agent | Transfer Agent | transfer | Replace transfer strategy selection with frozen direct source transfer T1. |
| A4_no_adaptation_agent | Adaptation Agent | missingness | Replace adaptive action selection with fixed train-only median imputation. |
| A5_no_gate | Evaluation Gate | lifecycle | Disable independent admission constraints; finite/shape checks remain for runnable candidates; shared runtime output safety remains. |
| A6_no_uncertainty | Uncertainty Estimation | lifecycle | Disable interval calibration and the interval-coverage admission constraint; observed-error risk remains available. |
| A7_no_rollback | Rollback | lifecycle | Keep monitoring and gate, but suppress rollback actions after persistent degradation. |
| A8_rules | LLM Agent replaced by rules | transfer + missingness + lifecycle | Executable deterministic-to-fixed-rule proxy; literal LLM-to-rule is separately marked not configured. |
| A9_planning_only | Professional algorithm tools | operator execution | Generate plans but do not execute numerical tools; no downstream numerical output is claimed. |

## A1：能力画像与检索

| 方法 | F1 | 精确集合 | Top-1 | 不兼容拒绝 | 规划耗时 s |
|---|---:|---:|---:|---:|---:|
| A0_full | 1.0000 | 100.00% | 100.00% | 100.00% | 0.008028 |
| A1_no_capability | 0.2333 | 10.00% | 50.00% | 30.00% | 0.001426 |
| M5_capability_rules | 1.0000 | 100.00% | 100.00% | 100.00% | 0.008414 |

## A3/A8：迁移与目标标签预算

| 延迟 | 预算 | A0 RMSE | A1 无画像 | A3 固定直传 | A8 固定规则 | A0 选择策略 |
|---:|---:|---:|---:|---:|---:|---|
| 0 | 0.00% | 0.2105 | 0.2105 | 0.1042 | 0.2105 | T4_coral |
| 0 | 1.00% | 0.1416 | 0.1391 | 0.1042 | 0.1277 | T0_from_scratch, T1_direct, T2_fine_tune, T3_feature_alignment, T4_coral |
| 0 | 5.00% | 0.1824 | 0.1785 | 0.1042 | 0.1581 | T0_from_scratch, T1_direct, T2_fine_tune |
| 0 | 10.00% | 0.1042 | 0.1042 | 0.1042 | 0.1344 | T1_direct |
| 0 | 20.00% | 0.1788 | 0.1751 | 0.1042 | 0.1737 | T0_from_scratch, T1_direct, T2_fine_tune |
| 120 | 0.00% | 0.2191 | 0.2191 | 0.1117 | 0.2191 | T4_coral |
| 120 | 1.00% | 0.1424 | 0.1443 | 0.1117 | 0.1364 | T0_from_scratch, T1_direct, T2_fine_tune, T3_feature_alignment, T4_coral |
| 120 | 5.00% | 0.2002 | 0.1957 | 0.1117 | 0.1610 | T0_from_scratch, T1_direct, T2_fine_tune |
| 120 | 10.00% | 0.1154 | 0.1187 | 0.1117 | 0.1402 | T1_direct, T2_fine_tune, T3_feature_alignment |
| 120 | 20.00% | 0.1206 | 0.1271 | 0.1117 | 0.1802 | T1_direct, T2_fine_tune, T3_feature_alignment |
- A3 固定直传在 9/10 个延迟×预算条件点估计低于 A0，另有 1 个并列；不能据此声称迁移 Agent 普遍增益。

## A2/A4/A8：缺失适应（种子与 fold 平均）

| 延迟 | 机制 | 比例 | A0 | A2 无特征知识 | A4 固定 Median | A8 固定规则 | 固定 KNN |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | mcar | 10.00% | 0.1083 | 0.1108 | 0.1102 | 0.1100 | 0.1072 |
| 0 | mcar | 30.00% | 0.1109 | 0.1118 | 0.1169 | 0.1110 | 0.1104 |
| 0 | mcar | 50.00% | 0.1118 | 0.1124 | 0.1216 | 0.1125 | 0.1125 |
| 0 | continuous | 10.00% | 0.1074 | 0.1097 | 0.1085 | 0.1083 | 0.1062 |
| 0 | continuous | 30.00% | 0.1109 | 0.1113 | 0.1155 | 0.1106 | 0.1099 |
| 0 | continuous | 50.00% | 0.1111 | 0.1123 | 0.1214 | 0.1120 | 0.1120 |
| 0 | structural | 10.00% | 0.1127 | 0.1127 | 0.1143 | 0.1143 | 0.1110 |
| 0 | structural | 30.00% | 0.1110 | 0.1121 | 0.1144 | 0.1098 | 0.1098 |
| 0 | structural | 50.00% | 0.1059 | 0.1092 | 0.1070 | 0.1059 | 0.1059 |
| 0 | importance | 10.00% | 0.1122 | 0.1122 | 0.1211 | 0.1211 | 0.1122 |
| 0 | importance | 30.00% | 0.1109 | 0.1109 | 0.1155 | 0.1107 | 0.1107 |
| 0 | importance | 50.00% | 0.1110 | 0.1114 | 0.1168 | 0.1106 | 0.1106 |
| 0 | joint | 10.00% | 0.1066 | 0.1101 | 0.1083 | 0.1081 | 0.1059 |
| 0 | joint | 30.00% | 0.1108 | 0.1125 | 0.1187 | 0.1107 | 0.1105 |
| 0 | joint | 50.00% | 0.1103 | 0.1111 | 0.1165 | 0.1102 | 0.1102 |
| 120 | mcar | 10.00% | 0.1159 | 0.1166 | 0.1205 | 0.1200 | 0.1157 |
| 120 | mcar | 30.00% | 0.1204 | 0.1207 | 0.1311 | 0.1210 | 0.1202 |
| 120 | mcar | 50.00% | 0.1222 | 0.1218 | 0.1377 | 0.1228 | 0.1228 |
| 120 | continuous | 10.00% | 0.1151 | 0.1153 | 0.1184 | 0.1181 | 0.1146 |
| 120 | continuous | 30.00% | 0.1197 | 0.1196 | 0.1282 | 0.1209 | 0.1195 |
| 120 | continuous | 50.00% | 0.1213 | 0.1211 | 0.1366 | 0.1220 | 0.1220 |
| 120 | structural | 10.00% | 0.1205 | 0.1200 | 0.1249 | 0.1249 | 0.1205 |
| 120 | structural | 30.00% | 0.1220 | 0.1228 | 0.1261 | 0.1186 | 0.1186 |
| 120 | structural | 50.00% | 0.1143 | 0.1178 | 0.1164 | 0.1145 | 0.1145 |
| 120 | importance | 10.00% | 0.1217 | 0.1181 | 0.1349 | 0.1349 | 0.1213 |
| 120 | importance | 30.00% | 0.1208 | 0.1208 | 0.1275 | 0.1205 | 0.1205 |
| 120 | importance | 50.00% | 0.1217 | 0.1217 | 0.1316 | 0.1206 | 0.1206 |
| 120 | joint | 10.00% | 0.1143 | 0.1153 | 0.1179 | 0.1174 | 0.1142 |
| 120 | joint | 30.00% | 0.1211 | 0.1221 | 0.1361 | 0.1227 | 0.1223 |
| 120 | joint | 50.00% | 0.1200 | 0.1210 | 0.1341 | 0.1221 | 0.1221 |
- A0 在 30/30 个延迟×机制×比例条件点估计低于固定 Median（A4）；统计显著性须看逐条件 Holm 结果，不能把点估计当作普遍结论。

## A5/A6/A7/A8：生命周期与 H7/H8

| 延迟 | 场景 | 方法 | RMSE | 不安全率 | 覆盖 | 更新 | 错误更新（固定） | 回退 | 回退被抑制 | 推理 ms/行 | 适配 s/提案 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | clean | A0_full | 0.1044 | 2.41% | 90.46% | 0.67 | 50.00% | 0.33 | 0.00 | 0.032 | 0.055 |
| 0 | clean | A5_no_gate | 0.1234 | 4.93% | 87.48% | 1.67 | 83.33% | 1.33 | 0.00 | 0.034 | 0.077 |
| 0 | clean | A6_no_uncertainty | 0.1044 | 2.41% | — | 0.67 | 50.00% | 0.33 | 0.00 | 0.032 | 0.052 |
| 0 | clean | A7_no_rollback | 0.1121 | 3.27% | 88.24% | 0.33 | 100.00% | 0.00 | 0.33 | 0.032 | 0.055 |
| 0 | clean | A8_rules | 0.1034 | 2.14% | 90.43% | 2.33 | 22.22% | 0.33 | 0.00 | 0.037 | 0.061 |
| 0 | clean | S0_static | 0.1042 | 2.41% | 90.38% | 0.00 | — | 0.00 | 0.00 | 0.000 | — |
| 0 | clean | S3_online | 0.0983 | 2.17% | 91.61% | 0.00 | — | 0.00 | 0.00 | 3.032 | — |
| 0 | clean | S4_shadow | 0.1109 | 3.16% | 88.69% | 0.67 | 50.00% | 0.00 | 0.00 | 0.032 | 0.062 |
| 0 | stress | A0_full | 0.1366 | 6.65% | 80.21% | 1.44 | 76.19% | 1.00 | 0.00 | 0.033 | 0.054 |
| 0 | stress | A5_no_gate | 0.1528 | 9.23% | 76.98% | 3.56 | 94.07% | 2.67 | 0.00 | 0.034 | 0.057 |
| 0 | stress | A6_no_uncertainty | 0.1373 | 6.74% | — | 1.78 | 76.19% | 1.33 | 0.00 | 0.033 | 0.052 |
| 0 | stress | A7_no_rollback | 0.1787 | 15.99% | 69.70% | 0.89 | 92.86% | 0.00 | 0.67 | 0.032 | 0.052 |
| 0 | stress | A8_rules | 0.1401 | 7.15% | 79.92% | 1.78 | 50.00% | 1.22 | 0.00 | 0.033 | 0.053 |
| 0 | stress | S0_static | 0.1298 | 5.52% | 82.63% | 0.00 | — | 0.00 | 0.00 | 0.000 | — |
| 0 | stress | S3_online | 0.1156 | 4.12% | 87.07% | 0.00 | — | 0.00 | 0.00 | 2.966 | — |
| 0 | stress | S4_shadow | 0.1692 | 12.66% | 72.26% | 3.44 | 61.67% | 0.00 | 0.00 | 0.032 | 0.054 |
| 120 | clean | A0_full | 0.1128 | 3.03% | 91.02% | 1.00 | 75.00% | 0.67 | 0.00 | 0.033 | 0.058 |
| 120 | clean | A5_no_gate | 0.1342 | 5.68% | 88.37% | 1.67 | 66.67% | 1.33 | 0.00 | 0.032 | 0.061 |
| 120 | clean | A6_no_uncertainty | 0.1128 | 3.03% | — | 1.00 | 75.00% | 0.67 | 0.00 | 0.031 | 0.062 |
| 120 | clean | A7_no_rollback | 0.1275 | 5.20% | 87.05% | 0.67 | 100.00% | 0.00 | 0.67 | 0.030 | 0.059 |
| 120 | clean | A8_rules | 0.1102 | 2.52% | 91.56% | 2.67 | 22.22% | 0.67 | 0.00 | 0.031 | 0.056 |
| 120 | clean | S0_static | 0.1117 | 2.95% | 91.05% | 0.00 | — | 0.00 | 0.00 | 0.000 | — |
| 120 | clean | S3_online | 0.1005 | 2.01% | 93.54% | 0.00 | — | 0.00 | 0.00 | 3.035 | — |
| 120 | clean | S4_shadow | 0.1265 | 4.93% | 87.56% | 1.33 | 75.00% | 0.00 | 0.00 | 0.032 | 0.060 |
| 120 | stress | A0_full | 0.1752 | 14.32% | 72.83% | 2.89 | 63.89% | 1.56 | 0.00 | 0.033 | 0.056 |
| 120 | stress | A5_no_gate | 0.1859 | 15.44% | 71.34% | 4.33 | 71.30% | 2.67 | 0.00 | 0.032 | 0.055 |
| 120 | stress | A6_no_uncertainty | 0.1721 | 13.23% | — | 3.33 | 50.00% | 1.67 | 0.00 | 0.032 | 0.055 |
| 120 | stress | A7_no_rollback | 0.2096 | 22.88% | 64.80% | 1.67 | 70.37% | 0.00 | 1.11 | 0.033 | 0.055 |
| 120 | stress | A8_rules | 0.1784 | 15.28% | 71.93% | 2.33 | 66.67% | 1.56 | 0.00 | 0.033 | 0.055 |
| 120 | stress | S0_static | 0.1658 | 12.12% | 75.85% | 0.00 | — | 0.00 | 0.00 | 0.000 | — |
| 120 | stress | S3_online | 0.1310 | 5.55% | 86.89% | 0.00 | — | 0.00 | 0.00 | 3.073 | — |
| 120 | stress | S4_shadow | 0.1966 | 18.26% | 68.47% | 4.89 | 50.00% | 0.00 | 0.00 | 0.036 | 0.055 |
- 0 分钟 / clean：A0 RMSE 0.1044；相对 S0/S3/S4/A5/A7 的差值（对照−A0）分别为 -0.0002, -0.0061, 0.0065, 0.0189, 0.0076。正值表示 A0 更优，不能仅凭点估计声称普遍成立。
- 0 分钟 / stress：A0 RMSE 0.1366；相对 S0/S3/S4/A5/A7 的差值（对照−A0）分别为 -0.0068, -0.0210, 0.0326, 0.0162, 0.0421。正值表示 A0 更优，不能仅凭点估计声称普遍成立。
- 120 分钟 / clean：A0 RMSE 0.1128；相对 S0/S3/S4/A5/A7 的差值（对照−A0）分别为 -0.0011, -0.0123, 0.0136, 0.0213, 0.0146。正值表示 A0 更优，不能仅凭点估计声称普遍成立。
- 120 分钟 / stress：A0 RMSE 0.1752；相对 S0/S3/S4/A5/A7 的差值（对照−A0）分别为 -0.0094, -0.0441, 0.0214, 0.0107, 0.0344。正值表示 A0 更优，不能仅凭点估计声称普遍成立。
- H7：A0 在 4/4 个条件点估计低于 S4（Holm 显著 3/4）；低于无门控 A5 4/4、低于无回退 A7 4/4。这支持门控/回退的局部价值，不是普遍 Agent 增益。
- H8：S0 点估计在 4/4 个条件低于 A0（Holm 显著 0/4）；S3 在线基线在 4/4 个条件低于 A0（Holm 显著 4/4）。因此不能声称保持模型普遍最优，也不能把 S3 增益归因于 Agent。

## 模型家族与工况代理

| 延迟 | 模型 | 全体 RMSE | 训练 s | 推理 ms/行 |
|---:|---|---:|---:|---:|
| 0 | persistence | 0.1253 | 0.002 | 0.001 |
| 0 | ridge | 0.1042 | 0.059 | 0.003 |
| 0 | pls | 0.1047 | 0.079 | 0.003 |
| 0 | svr | 0.1458 | 5.909 | 0.334 |
| 0 | random_forest | 0.1055 | 38.647 | 0.018 |
| 120 | persistence | 0.1399 | 0.002 | 0.000 |
| 120 | ridge | 0.1117 | 0.056 | 0.002 |
| 120 | pls | 0.1109 | 0.088 | 0.003 |
| 120 | svr | 0.1491 | 6.091 | 0.344 |
| 120 | random_forest | 0.1102 | 38.317 | 0.016 |

| 延迟 | 工况代理 | 低 | 中 | 高 |
|---:|---|---:|---:|---:|
| 0 | last_si | 0.1015 | 0.0895 | 0.1294 |
| 0 | latest__Th | 0.1107 | 0.1030 | — |
| 120 | last_si | 0.1169 | 0.0925 | 0.1372 |
| 120 | latest__Th | 0.1193 | 0.0955 | — |
- 以下工况代理在所有测试折中均无样本，显示为 —：0/latest__Th/high, 120/latest__Th/high；这是分布覆盖不足，不是零误差。

## A9：仅规划、不使用专业算法工具

| 方法 | 计划正确率 | 依赖完整率 | 计划工具数 | 执行工具数 | 下游可用 |
|---|---:|---:|---:|---:|---:|
| A0_full | 100.00% | 100.00% | 1.62 | 1.62 | 100.00% |
| A8_rules | 100.00% | 100.00% | 1.62 | 1.62 | 100.00% |
| A9_planning_only | 100.00% | 100.00% | 1.62 | 0.00 | 0.00% |

## 配对时间块统计（关键对照）

| 组件 | 延迟 | 条件 | 对照 | ΔRMSE | 95% CI | Holm p | 块数 |
|---|---:|---|---|---:|---|---:|---:|
| transfer | 0 | budget=0% | A1_no_capability | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| transfer | 0 | budget=0% | A3_no_transfer_agent | -0.1351 | [-0.2054, -0.0550] | 0.0060 | 44 |
| transfer | 0 | budget=0% | A8_rules | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| transfer | 0 | budget=20% | A1_no_capability | -0.0015 | [-0.0043, 0.0002] | 0.1838 | 44 |
| transfer | 0 | budget=20% | A3_no_transfer_agent | -0.1646 | [-0.2591, -0.0481] | 0.0060 | 44 |
| transfer | 0 | budget=20% | A8_rules | -0.0567 | [-0.0868, -0.0111] | 0.0120 | 44 |
| missingness | 0 | mcar/0.3 | A2_no_feature_knowledge | 0.0010 | [0.0004, 0.0016] | 0.0240 | 44 |
| missingness | 0 | mcar/0.3 | A4_no_adaptation_agent | 0.0061 | [0.0021, 0.0109] | 0.0080 | 44 |
| missingness | 0 | mcar/0.3 | A8_rules | 0.0000 | [-0.0010, 0.0011] | 0.9590 | 44 |
| missingness | 0 | mcar/0.3 | M2_knn | -0.0005 | [-0.0013, 0.0003] | 0.5355 | 44 |
| model_family | 0 | all | persistence | 0.0212 | [0.0189, 0.0237] | 0.0080 | 44 |
| model_family | 0 | all | pls | 0.0003 | [-0.0002, 0.0009] | 0.5075 | 44 |
| model_family | 0 | all | svr | 0.0492 | [0.0118, 0.0945] | 0.0080 | 44 |
| model_family | 0 | all | random_forest | 0.0011 | [-0.0019, 0.0042] | 0.6154 | 44 |
| lifecycle | 0 | clean | A5_no_gate | 0.0190 | [0.0019, 0.0357] | 0.0480 | 44 |
| lifecycle | 0 | clean | A6_no_uncertainty | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| lifecycle | 0 | clean | A7_no_rollback | 0.0070 | [0.0001, 0.0162] | 0.1798 | 44 |
| lifecycle | 0 | clean | A8_rules | -0.0010 | [-0.0029, 0.0009] | 0.7313 | 44 |
| lifecycle | 0 | clean | S0_static | -0.0002 | [-0.0006, 0.0000] | 0.7313 | 44 |
| lifecycle | 0 | clean | S3_online | -0.0061 | [-0.0074, -0.0049] | 0.0140 | 44 |
| lifecycle | 0 | clean | S4_shadow | 0.0059 | [0.0001, 0.0140] | 0.1798 | 44 |
| lifecycle | 0 | stress | A5_no_gate | 0.0165 | [0.0003, 0.0306] | 0.2078 | 44 |
| lifecycle | 0 | stress | A6_no_uncertainty | 0.0008 | [0.0000, 0.0021] | 0.4396 | 44 |
| lifecycle | 0 | stress | A7_no_rollback | 0.0452 | [0.0228, 0.0681] | 0.0140 | 44 |
| lifecycle | 0 | stress | A8_rules | 0.0037 | [-0.0010, 0.0107] | 0.4396 | 44 |
| lifecycle | 0 | stress | S0_static | -0.0068 | [-0.0164, 0.0000] | 0.2078 | 44 |
| lifecycle | 0 | stress | S3_online | -0.0208 | [-0.0319, -0.0112] | 0.0140 | 44 |
| lifecycle | 0 | stress | S4_shadow | 0.0346 | [0.0136, 0.0596] | 0.0140 | 44 |
| transfer | 120 | budget=0% | A1_no_capability | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| transfer | 120 | budget=0% | A3_no_transfer_agent | -0.1371 | [-0.2099, -0.0546] | 0.0060 | 44 |
| transfer | 120 | budget=0% | A8_rules | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| transfer | 120 | budget=20% | A1_no_capability | 0.0095 | [0.0001, 0.0206] | 0.0460 | 44 |
| transfer | 120 | budget=20% | A3_no_transfer_agent | -0.0096 | [-0.0164, -0.0016] | 0.0280 | 44 |
| transfer | 120 | budget=20% | A8_rules | 0.0964 | [0.0255, 0.1616] | 0.0060 | 44 |
| missingness | 120 | mcar/0.3 | A2_no_feature_knowledge | 0.0004 | [-0.0001, 0.0009] | 0.5215 | 44 |
| missingness | 120 | mcar/0.3 | A4_no_adaptation_agent | 0.0111 | [0.0049, 0.0190] | 0.0080 | 44 |
| missingness | 120 | mcar/0.3 | A8_rules | 0.0005 | [-0.0005, 0.0016] | 0.5994 | 44 |
| missingness | 120 | mcar/0.3 | M2_knn | -0.0002 | [-0.0011, 0.0008] | 0.7173 | 44 |
| model_family | 120 | all | persistence | 0.0279 | [0.0215, 0.0335] | 0.0080 | 44 |
| model_family | 120 | all | pls | -0.0010 | [-0.0021, -0.0002] | 0.0320 | 44 |
| model_family | 120 | all | svr | 0.0452 | [0.0116, 0.0858] | 0.0080 | 44 |
| model_family | 120 | all | random_forest | -0.0015 | [-0.0057, 0.0026] | 0.4515 | 44 |
| lifecycle | 120 | clean | A5_no_gate | 0.0222 | [0.0017, 0.0407] | 0.0799 | 44 |
| lifecycle | 120 | clean | A6_no_uncertainty | 0.0000 | [0.0000, 0.0000] | 1.0000 | 44 |
| lifecycle | 120 | clean | A7_no_rollback | 0.0152 | [0.0054, 0.0267] | 0.0140 | 44 |
| lifecycle | 120 | clean | A8_rules | -0.0027 | [-0.0056, 0.0001] | 0.1858 | 44 |
| lifecycle | 120 | clean | S0_static | -0.0013 | [-0.0033, 0.0001] | 0.1858 | 44 |
| lifecycle | 120 | clean | S3_online | -0.0126 | [-0.0157, -0.0096] | 0.0140 | 44 |
| lifecycle | 120 | clean | S4_shadow | 0.0144 | [0.0055, 0.0254] | 0.0140 | 44 |
| lifecycle | 120 | stress | A5_no_gate | 0.0106 | [-0.0067, 0.0274] | 0.4675 | 44 |
| lifecycle | 120 | stress | A6_no_uncertainty | -0.0033 | [-0.0086, 0.0005] | 0.4675 | 44 |
| lifecycle | 120 | stress | A7_no_rollback | 0.0351 | [0.0172, 0.0515] | 0.0140 | 44 |
| lifecycle | 120 | stress | A8_rules | 0.0032 | [-0.0002, 0.0072] | 0.2637 | 44 |
| lifecycle | 120 | stress | S0_static | -0.0096 | [-0.0234, 0.0014] | 0.3357 | 44 |
| lifecycle | 120 | stress | S3_online | -0.0443 | [-0.0617, -0.0281] | 0.0140 | 44 |
| lifecycle | 120 | stress | S4_shadow | 0.0215 | [0.0053, 0.0371] | 0.0300 | 44 |

## 效率与资源

| 组件 | 平均墙钟 s | 平均 CPU s | CPU/墙钟 | 峰值 RSS MB |
|---|---:|---:|---:|---:|
| transfer | 1.357 | 1.355 | 0.999 | 639.8 |
| missingness | 14.374 | 14.353 | 0.999 | 639.8 |
| model_family | 45.123 | 45.087 | 0.999 | 687.0 |
| lifecycle | 61.610 | 58.527 | 0.950 | 687.0 |

- 峰值 RSS 是进程累计峰值，不是组件增量内存；生命周期沙箱 fork RSS 包含继承内存。时延是当前环境的观测值，不是生产 SLA。
- 工具调用次数、规划时延、算子执行时延、迁移拟合、插补、推理、适配与 CPU 资源均保存到 CSV。迁移 T0/T2 分别计时，共享域上下文另列；缺失的规划、测试动作预测与 KNN 插补分开计时，验证/测试共同插补成本另列。

## 外部数据与未完成边界

- ZJU 状态：`blocked_semantic_availability`；阻塞项：target_and_process_units_unknown, label_release_time_unavailable, timezone_unknown, former_si_construction_and_availability_unknown。本阶段不做跨设备训练或迁移。
- 字面 A8 LLM→规则：`not_configured`；现有 A8 规则对照不是 LLM 收益证据。
- A9 计划正确不等于数值任务成功；未执行工具时下游不可用。
- 单设备、三折测试、受控事件和代理工况不能替代跨设备/跨工艺或真实故障验证。

## 产物

- `e6_results.json`：完整配置、消融、泛化、统计、效率、外部准备度与 LLM 状态。
- `e6_retrieval.csv` / `e6_transfer_detail.csv` / `e6_missing_detail.csv` / `e6_model_detail.csv` / `e6_lifecycle_detail.csv`：逐任务/种子/折结果。
- `e6_statistics.csv`：配对块 Bootstrap、置信区间、原始 p 与 Holm p。
- `e6_lifecycle_decisions.csv` / [历史 E6 逐行预测](../../phase6/e6_lifecycle_predictions.csv.gz)（与参考复跑解压后逐字节相同，已省略重复副本）：版本、准入、回退与逐行预测。
- `e6_operator.csv` / `e6_efficiency.csv` / `e6_resources.csv`：A9 工具执行、规划/算子时延与 CPU/内存。
- `run_manifest.json` / `trace.jsonl` / `run.log`：复现与审计。

## 下一步

P3 仅在外部设备语义、单位、时间可用性和标签协议满足后开展；字面 A8 需要显式注入 LLM 客户端并记录调用/成本。
