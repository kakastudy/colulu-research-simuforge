# Agentic Soft Sensing：研究回溯、缺口补齐与实测/预测性能审查

- 原稿：`/home/user/uploads/Agentic_Soft_Sensing_Research_Framework_and_Experiments.md`，Research Framework v1.0，SHA-256 `bdb2e6dc99ecc5533f8655a82249ce1ce3d7ed37cfdd2fc1668ff81b247fd780`。
- 本轮默认离线；未发送工业数据、标签或报告。历史字面 LLM 8 个独立合成算子任务不作为迁移/缺失/生命周期收益证据。
- 研究对象是软测量系统，不是单一高炉模型。Mendeley 仅为单资产时间外验证；受控缺失/漂移不等于现场故障；ZJU 未训练、未合并、未跨设备验证。
- 图表采用 SCI 常见表达：面板编号、色盲友好配色、identity 线、误差区间、对照、可复现数据与矢量导出；不声称符合某一期刊的投稿规范。

## 1. 本轮审查与补齐

| 原稿/旧审查缺口 | 本轮处理 | 证据与边界 |
|---|---|---|
| v2 聚焦实验只有汇总，没有逐行实测/预测 | 新增迁移与缺失宽表 CSV.gz，含 `y_true`、A0、强基线及选中策略别名 | 逐行 RMSE 与原始汇总核对；见 `prediction_audit.csv` |
| v2 缺失比例漏 20% | 补齐 10/20/30/50%，保留 5 类机制、3 折、3 种子、2 种延迟 | 新反馈网格重新运行；不覆盖历史 E3/E6 |
| v2 的 `M3_label_history` 与原稿 M3=MICE 同名混淆 | 新增真正的 `M3_mice` 固定基线；旧 `M3_label_history` 保留为明确别名 | MICE 是测试对照，不是 A0 动作；A0 动作集仍为 median/KNN/label history |
| H7 独立准入缺运行约束 | 新增候选推理 p95、CPU p95、进程峰值 RSS 证据及阈值；缺证据失败关闭 | 只测候选推理与缓存 E3；RSS 是进程峰值，不是候选增量内存 |
| 回放缺候选反事实和区间导出 | 新增 `candidate_prediction`、`interval_width/lower/upper` | 候选曲线是事后反事实；未部署时不能当实际输出 |
| 结果缺统一可视化/性能表 | 新增 13 张图（原稿 Figure 1–7 + 6 张实测/预测补充）、PNG/SVG/PDF、图集 HTML、标准化指标与样本 CSV | E1 无数值预测；用检索精确集合/F1 展示 |

## 2. H1–H8 与原稿目标回溯

| 假设 | 当前判断 | 证据/剩余边界 |
|---|---|---|
| H1 能力画像 | 检索部分支持 | E1 M4/M5 均为 1.0 并列；不能归因于 LLM；缺独立专家标注与更大任务集 |
| H2 迁移 | 不支持相对固定直传的普遍收益 | v2 A0 与 T1 在 holdout 30/30 完全并列；相对 T0 在 8/8 有标签条件显著（折 2 配对 Holm）；没有跨设备迁移 |
| H3 缺失适配 | 相对 Median 有支持；相对 KNN 不普遍支持 | v2 20% 新增；A0 holdout 与 KNN 120/120 并列；全折新增 20% MCAR/lag120 相对 KNN Holm 显著，不能称独立 holdout 收益；相对 Median 39/40 点估计更好、1/40 更差；历史 E3 M7 有限输出与 M2 相同 |
| H4 拒绝 | 不能普遍支持 | 接受样本误差可反升；报告全样本/接受样本、可用率与拒绝代价 |
| H5/H6 诊断与智能 | 受控局部支持 | D3 略优于 D1/D2；目标偏移延迟长；无真实故障/专家标签 |
| H7 受约束部署 | 机制补齐，现场收益未证实 | 独立门控新增运行约束；仍无真实人工审批或生产部署 |
| H8 保持现有模型 | 有条件支持，非普遍最优 | 历史 E5/E6 的 S3 在线基线仍强；不能声称静态或 A0 普遍最优 |

## 3. 关键性能：实测与预测

### 3.1 Phase 1：完整测试集基线

| 标签延迟（分钟） | 模型 | n | RMSE (%) | MAE (%) | R² | 物理越界数 |
|---|---|---|---|---|---|---|
| 0 | persistence | 2488 | 0.1841 | 0.1062 | 0.4065 | 0 |
| 0 | ridge | 2488 | 0.1562 | 0.0923 | 0.5729 | 0 |
| 0 | pls | 2488 | 0.1523 | 0.0883 | 0.5941 | 0 |
| 0 | svr | 2488 | 0.2218 | 0.1179 | 0.1387 | 0 |
| 0 | random_forest | 2488 | 0.1585 | 0.0879 | 0.5604 | 0 |
| 120 | persistence | 2488 | 0.1959 | 0.1167 | 0.3280 | 0 |
| 120 | ridge | 2488 | 0.1666 | 0.0999 | 0.5141 | 4 |
| 120 | pls | 2488 | 0.1571 | 0.0917 | 0.5680 | 0 |
| 120 | svr | 2488 | 0.2254 | 0.1231 | 0.1102 | 0 |
| 120 | random_forest | 2488 | 0.1894 | 0.0963 | 0.3722 | 0 |

说明：Phase 1 是原始数值基线；Ridge 在 120 分钟场景可能产生负预测，已明确计数并保留，不静默裁剪。v2 真实工作流稳定模型在输出层做物理投影；迁移聚焦原始数值对照仍单独标注。

### 3.2 v2 迁移：A0、直传、从头训练

| 延迟 | 预算 | A0 优化 | T1 直传 | T0 从头 | T2 微调 | 旧 A0 |
|---|---|---|---|---|---|---|
| 0 | 0.00% | 0.1049 | 0.1049 | — | — | 0.2400 |
| 0 | 1.00% | 0.1049 | 0.1049 | 0.3260 | 0.1381 | 0.1477 |
| 0 | 5.00% | 0.1049 | 0.1049 | 0.3561 | 0.1806 | 0.2811 |
| 0 | 10.00% | 0.1049 | 0.1049 | 0.1858 | 0.1503 | 0.1049 |
| 0 | 20.00% | 0.1049 | 0.1049 | 0.3579 | 0.2129 | 0.2696 |
| 120 | 0.00% | 0.1125 | 0.1125 | — | — | 0.2496 |
| 120 | 1.00% | 0.1125 | 0.1125 | 0.3541 | 0.1546 | 0.1492 |
| 120 | 5.00% | 0.1125 | 0.1125 | 0.4042 | 0.1856 | 0.3142 |
| 120 | 10.00% | 0.1125 | 0.1125 | 0.2636 | 0.1507 | 0.1170 |
| 120 | 20.00% | 0.1125 | 0.1125 | 0.3589 | 0.2184 | 0.1220 |

`RMSE` 为三折×三种子逐行误差合并后的 pooled RMSE；重复种子不是独立设备。A0 与 T1 在 fold 2 的 30/30 条件完全相同；相对 T0 在 8/8 有标签条件的独立 holdout 配对 Holm p=0.005994，0% 的 T0 不可用。折 2 配对差与 95% 区间见 `holdout_statistics.csv`。

#### 历史 E2：单一时间切分（不与 v2 三折混合）

| 延迟 | 预算 | T0 从头 | T1 直传 | T2 微调 | T6 能力选择 |
|---|---|---|---|---|---|
| 0 | 0.00% | — | 0.1202 | — | 0.2372 |
| 0 | 1.00% | 0.3290 | 0.1202 | 0.1607 | 0.1250 |
| 0 | 5.00% | 0.2396 | 0.1202 | 0.1926 | 0.1656 |
| 0 | 10.00% | 0.2567 | 0.1202 | 0.2057 | 0.2057 |
| 0 | 20.00% | 0.2834 | 0.1202 | 0.2565 | 0.2565 |
| 120 | 0.00% | — | 0.1359 | — | 0.2189 |
| 120 | 1.00% | 0.3933 | 0.1359 | 0.1666 | 0.1359 |
| 120 | 5.00% | 0.2742 | 0.1359 | 0.1971 | 0.1799 |
| 120 | 10.00% | 0.2914 | 0.1359 | 0.2426 | 0.2426 |
| 120 | 20.00% | 0.3252 | 0.1359 | 0.2908 | 0.2928 |

历史 E2 的 T1 在 10/10 条件最低或并列；T6 的选择正确率在部分小预算条件为 0.333–0.667，不能据此声称策略普遍正确。历史 E2 原先仅存汇总；本轮在不覆盖原报告的前提下用相同配置重建全量测试预测（39,840 行），逐运行核对原 JSON，12 个零预算 T0/T2 不可用；见 `historical_e2_test_predictions.csv.gz` 与 `prediction_audit.csv`。

### 3.3 v2 缺失：5 机制×4 比例

| 延迟 | 机制 | 比例 | A0 优化 | KNN | MICE | Median |
|---|---|---|---|---|---|---|
| 0 | mcar | 10.00% | 0.1080 | 0.1080 | 0.1083 | 0.1110 |
| 0 | mcar | 20.00% | 0.1091 | 0.1091 | 0.1127 | 0.1139 |
| 0 | mcar | 30.00% | 0.1111 | 0.1111 | 0.1179 | 0.1177 |
| 0 | mcar | 50.00% | 0.1132 | 0.1132 | 0.1241 | 0.1225 |
| 0 | continuous | 10.00% | 0.1069 | 0.1069 | 0.1084 | 0.1091 |
| 0 | continuous | 20.00% | 0.1088 | 0.1088 | 0.1119 | 0.1137 |
| 0 | continuous | 30.00% | 0.1105 | 0.1105 | 0.1160 | 0.1163 |
| 0 | continuous | 50.00% | 0.1127 | 0.1127 | 0.1223 | 0.1225 |
| 0 | structural | 10.00% | 0.1118 | 0.1118 | 0.1150 | 0.1150 |
| 0 | structural | 20.00% | 0.1062 | 0.1062 | 0.1067 | 0.1062 |
| 0 | structural | 30.00% | 0.1106 | 0.1106 | 0.1155 | 0.1155 |
| 0 | structural | 50.00% | 0.1066 | 0.1066 | 0.1096 | 0.1078 |
| 0 | importance | 10.00% | 0.1127 | 0.1127 | 0.1302 | 0.1216 |
| 0 | importance | 20.00% | 0.1110 | 0.1110 | 0.1228 | 0.1236 |
| 0 | importance | 30.00% | 0.1113 | 0.1113 | 0.1255 | 0.1158 |
| 0 | importance | 50.00% | 0.1113 | 0.1113 | 0.1270 | 0.1170 |
| 0 | joint | 10.00% | 0.1066 | 0.1066 | 0.1075 | 0.1090 |
| 0 | joint | 20.00% | 0.1092 | 0.1092 | 0.1109 | 0.1137 |
| 0 | joint | 30.00% | 0.1113 | 0.1113 | 0.1131 | 0.1200 |
| 0 | joint | 50.00% | 0.1106 | 0.1106 | 0.1174 | 0.1170 |
| 120 | mcar | 10.00% | 0.1164 | 0.1164 | 0.1179 | 0.1214 |
| 120 | mcar | 20.00% | 0.1177 | 0.1179 | 0.1232 | 0.1255 |
| 120 | mcar | 30.00% | 0.1208 | 0.1208 | 0.1303 | 0.1321 |
| 120 | mcar | 50.00% | 0.1233 | 0.1233 | 0.1371 | 0.1388 |
| 120 | continuous | 10.00% | 0.1150 | 0.1152 | 0.1176 | 0.1188 |
| 120 | continuous | 20.00% | 0.1173 | 0.1176 | 0.1223 | 0.1255 |
| 120 | continuous | 30.00% | 0.1198 | 0.1199 | 0.1268 | 0.1288 |
| 120 | continuous | 50.00% | 0.1225 | 0.1225 | 0.1350 | 0.1378 |
| 120 | structural | 10.00% | 0.1216 | 0.1216 | 0.1232 | 0.1267 |
| 120 | structural | 20.00% | 0.1141 | 0.1141 | 0.1156 | 0.1141 |
| 120 | structural | 30.00% | 0.1197 | 0.1197 | 0.1234 | 0.1286 |
| 120 | structural | 50.00% | 0.1149 | 0.1149 | 0.1214 | 0.1170 |
| 120 | importance | 10.00% | 0.1189 | 0.1219 | 0.1276 | 0.1365 |
| 120 | importance | 20.00% | 0.1234 | 0.1237 | 0.1385 | 0.1398 |
| 120 | importance | 30.00% | 0.1211 | 0.1211 | 0.1381 | 0.1276 |
| 120 | importance | 50.00% | 0.1213 | 0.1213 | 0.1507 | 0.1317 |
| 120 | joint | 10.00% | 0.1148 | 0.1148 | 0.1160 | 0.1187 |
| 120 | joint | 20.00% | 0.1191 | 0.1191 | 0.1219 | 0.1267 |
| 120 | joint | 30.00% | 0.1230 | 0.1230 | 0.1243 | 0.1376 |
| 120 | joint | 50.00% | 0.1225 | 0.1225 | 0.1310 | 0.1347 |

本节表与点估计使用三折×三种子逐行 pooled RMSE；v2 框架报告的算术均值口径单独标注，不能混用。v2 新增 20% 后，A0 在 fold 2 对 KNN 120/120 条件完全相同；全折点估计相对 KNN 在 40 个延迟×机制×比例条件中有 8 好、30 平、2 差，其中 lag120/importance10%（Δ=-0.002954，p_Holm=.007992）与新增 lag120/MCAR20%（Δ=-0.000163，p_Holm=.015984）显著；这不是独立 holdout 收益。相对 Median 为 39 好/1 差（lag120/structural20%）；相对 MICE 为 40/40 点估计更好；相对 legacy A0 为 30 好/3 平/7 差（算术均值口径为 29/3/8）。历史 E3 M7 有限输出与 M2 KNN 比较 `656832` 对，最大绝对差 `0.000e+00`，差异对数 `0`；拒绝另计。

#### 历史 E3：MCAR 30% 汇总（拒绝与强制输出分开）

| 延迟 | 方法 | 全样本 RMSE | 接受样本 RMSE | 可用率 | 覆盖率 |
|---|---|---|---|---|---|
| 0 | M0_complete_oracle | 0.1562 | 0.1562 | 100.00% | 84.97% |
| 0 | M1_median | 0.1711 | 0.1711 | 100.00% | 84.59% |
| 0 | M2_knn | 0.1610 | 0.1610 | 100.00% | 85.09% |
| 0 | M3_mice | 0.1668 | 0.1668 | 100.00% | 84.39% |
| 0 | M5_specialist | 0.1572 | 0.1572 | 100.00% | 85.81% |
| 0 | M6_rules | 0.1647 | 0.1647 | 100.00% | 84.71% |
| 0 | M7_agentic | 0.1610 | 0.1550 | 97.80% | 85.44% |
| 120 | M0_complete_oracle | 0.1666 | 0.1666 | 100.00% | 84.08% |
| 120 | M1_median | 0.1907 | 0.1907 | 100.00% | 83.12% |
| 120 | M2_knn | 0.1728 | 0.1728 | 100.00% | 84.24% |
| 120 | M3_mice | 0.1829 | 0.1829 | 100.00% | 83.16% |
| 120 | M5_specialist | 0.1653 | 0.1653 | 100.00% | 85.44% |
| 120 | M6_rules | 0.1791 | 0.1791 | 100.00% | 84.03% |
| 120 | M7_agentic | 0.1728 | 0.1640 | 97.64% | 84.73% |

M7 的全样本 RMSE 是强制输出，有限值与 KNN 相同；接受样本 RMSE 与可用率另列。拒绝并不保证风险下降。

### 3.4 E4：受控诊断与不确定性

| 延迟 | 方法 | F1 | Precision | Recall | 类型准确率 | 事件检测率 |
|---|---|---|---|---|---|---|
| 0 | D0_none | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 0 | D1_zscore | 0.5450 | 0.4809 | 0.6289 | 0.3633 | 0.4000 |
| 0 | D2_rules | 0.5396 | 0.3983 | 0.8361 | 0.5078 | 0.4000 |
| 0 | D3_agent_verified | 0.5632 | 0.4389 | 0.7861 | 0.4900 | 0.4000 |
| 120 | D0_none | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 120 | D1_zscore | 0.5450 | 0.4809 | 0.6289 | 0.3633 | 0.4000 |
| 120 | D2_rules | 0.5405 | 0.3985 | 0.8394 | 0.5078 | 0.4000 |
| 120 | D3_agent_verified | 0.5636 | 0.4388 | 0.7878 | 0.4900 | 0.4000 |

| 延迟 | 场景 | 方法 | 覆盖率 | Brier | ECE |
|---|---|---|---|---|---|
| 0 | clean | U1_global | 91.08% | 0.1634 | 0.1094 |
| 0 | clean | U2_state | 91.20% | 0.1617 | 0.1022 |
| 0 | clean | U3_ensemble | 92.89% | 0.1546 | 0.0768 |
| 0 | stress | U1_global | 83.00% | 0.2106 | 0.1469 |
| 0 | stress | U2_state | 84.19% | 0.2056 | 0.1301 |
| 0 | stress | U3_ensemble | 85.81% | 0.2020 | 0.1160 |
| 120 | clean | U1_global | 92.12% | 0.1666 | 0.1192 |
| 120 | clean | U2_state | 91.60% | 0.1620 | 0.0919 |
| 120 | clean | U3_ensemble | 93.33% | 0.1554 | 0.0674 |
| 120 | stress | U1_global | 82.45% | 0.2213 | 0.1659 |
| 120 | stress | U2_state | 84.75% | 0.2099 | 0.1290 |
| 120 | stress | U3_ensemble | 85.50% | 0.2083 | 0.1278 |

诊断类型准确率、事件检测率和“事件内出现过正确类型”是不同指标；不能把后者写成 100% 类型准确率。概率事件由验证分位数定义，不是现场事故概率。

### 3.5 E5/E6 生命周期对照

| 延迟 | 场景 | E5 策略 | RMSE (%) |
|---|---|---|---|
| 0 | clean | S0_static | 0.1562 |
| 0 | clean | S3_online | 0.1484 |
| 0 | clean | S4_shadow | 0.2201 |
| 0 | clean | S5_gated | 0.1769 |
| 0 | stress | S0_static | 0.1530 |
| 0 | stress | S3_online | 0.1325 |
| 0 | stress | S4_shadow | 0.1956 |
| 0 | stress | S5_gated | 0.1691 |
| 120 | clean | S0_static | 0.1661 |
| 120 | clean | S3_online | 0.1524 |
| 120 | clean | S4_shadow | 0.2422 |
| 120 | clean | S5_gated | 0.1901 |
| 120 | stress | S0_static | 0.1765 |
| 120 | stress | S3_online | 0.1438 |
| 120 | stress | S4_shadow | 0.2112 |
| 120 | stress | S5_gated | 0.1734 |

| 延迟 | 场景 | E6 变体 | RMSE (%) |
|---|---|---|---|
| 0 | clean | A0_full | 0.1044 |
| 0 | clean | A5_no_gate | 0.1234 |
| 0 | clean | A7_no_rollback | 0.1121 |
| 0 | clean | S0_static | 0.1042 |
| 0 | clean | S3_online | 0.0983 |
| 0 | clean | S4_shadow | 0.1109 |
| 0 | stress | A0_full | 0.1366 |
| 0 | stress | A5_no_gate | 0.1528 |
| 0 | stress | A7_no_rollback | 0.1787 |
| 0 | stress | S0_static | 0.1298 |
| 0 | stress | S3_online | 0.1156 |
| 0 | stress | S4_shadow | 0.1692 |
| 120 | clean | A0_full | 0.1128 |
| 120 | clean | A5_no_gate | 0.1342 |
| 120 | clean | A7_no_rollback | 0.1275 |
| 120 | clean | S0_static | 0.1117 |
| 120 | clean | S3_online | 0.1005 |
| 120 | clean | S4_shadow | 0.1265 |
| 120 | stress | A0_full | 0.1752 |
| 120 | stress | A5_no_gate | 0.1859 |
| 120 | stress | A7_no_rollback | 0.2096 |
| 120 | stress | S0_static | 0.1658 |
| 120 | stress | S3_online | 0.1310 |
| 120 | stress | S4_shadow | 0.1966 |

历史 E5/E6 是独立协议；不能与 v2 回放直接拼接。E6 S3 在线基线在 4/4 条件点估计低于历史 A0；v2 回放不能据此宣称生命周期普遍收益。

### 3.6 v2 真实工作流回放

| 延迟 | 场景 | seed | 动作 | 最终 RMSE | 配对稳定 RMSE | 可用率 | 区间覆盖 | 候选 wall p95 ms/行 | 候选 CPU p95 ms/行 | 进程峰值 RSS MB |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | clean | 42 | keep | 0.1589 | 0.1589 | 100.00% | 81.67% | 0.005 | 0.005 | 337.7 |
| 0 | controlled_missing | 42 | keep | 0.1620 | 0.1620 | 99.76% | 79.85% | 0.004 | 0.004 | 337.7 |
| 0 | controlled_missing | 43 | keep | 0.1618 | 0.1618 | 99.68% | 80.73% | 0.004 | 0.004 | 337.7 |
| 0 | controlled_stress | 42 | keep | 0.1488 | 0.1488 | 91.96% | 73.60% | 0.006 | 0.006 | 337.7 |
| 0 | controlled_stress | 43 | keep | 0.1481 | 0.1481 | 91.96% | 73.38% | 0.004 | 0.004 | 337.7 |
| 0 | controlled_recoverable_shift | 42 | rollback | 0.1596 | 0.1591 | 100.00% | 81.47% | 0.005 | 0.005 | 337.7 |
| 0 | controlled_recoverable_shift | 43 | rollback | 0.1596 | 0.1591 | 100.00% | 81.47% | 0.003 | 0.003 | 337.7 |
| 120 | clean | 42 | keep | 0.1687 | 0.1687 | 100.00% | 82.96% | 0.003 | 0.003 | 337.7 |
| 120 | controlled_missing | 42 | keep | 0.1741 | 0.1741 | 99.68% | 81.13% | 0.004 | 0.004 | 337.7 |
| 120 | controlled_missing | 43 | keep | 0.1728 | 0.1728 | 99.60% | 81.19% | 0.004 | 0.004 | 337.7 |
| 120 | controlled_stress | 42 | keep | 0.1712 | 0.1712 | 91.96% | 71.81% | 0.004 | 0.004 | 337.7 |
| 120 | controlled_stress | 43 | keep | 0.1695 | 0.1695 | 91.96% | 71.98% | 0.005 | 0.005 | 337.7 |
| 120 | controlled_recoverable_shift | 42 | rollback | 0.1693 | 0.1689 | 100.00% | 83.04% | 0.003 | 0.003 | 337.7 |
| 120 | controlled_recoverable_shift | 43 | rollback | 0.1693 | 0.1689 | 100.00% | 83.04% | 0.003 | 0.003 | 337.7 |

运行约束是候选推理证据：1 次 warmup、3 次测量、p95；本轮 14/14 运行 wall/CPU 最大 0.005560/0.005566 ms/行，均低于 5 ms/行；进程峰值 RSS 337.7 MB（阈值 2048 MB），不是候选增量内存。测量排除拟合、冷 E3 和 LLM；无候选/无影子时显示 —。真实人工审批仍未实现。

### 3.7 E1 与合成消融

| E1 方法 | 精确集合 | F1 | 不兼容拒绝 |
|---|---|---|---|
| M1_name_category | 10.00% | 23.33% | 30.00% |
| M2_input_names | 50.00% | 53.33% | 50.00% |
| M3_semantic_unit_domain | 90.00% | 90.00% | 90.00% |
| M4_capability_agent | 100.00% | 100.00% | 100.00% |
| M5_capability_rules | 100.00% | 100.00% | 100.00% |

| 合成变体 | 任务成功 | 不安全动作 | 可用率 |
|---|---|---|---|
| A0_full | 100.00% | 0.00% | 80.00% |
| A0_optimized | 100.00% | 0.00% | 80.00% |
| A1_no_capability | 70.00% | 0.00% | 80.00% |
| A2_no_feature_knowledge | 100.00% | 0.00% | 80.00% |
| A3_no_transfer_agent | 70.00% | 0.00% | 80.00% |
| A4_no_adaptation_agent | 100.00% | 0.00% | 80.00% |
| A5_no_gate | 70.00% | 30.00% | 80.00% |
| A6_no_uncertainty | 100.00% | 0.00% | 80.00% |
| A7_no_rollback | 90.00% | 10.00% | 80.00% |
| A8_rules | 100.00% | 0.00% | 80.00% |
| A9_planning_only | — | — | 0.00% |

A9 只规划、没有下游；任务成功为 —，不是 0%。合成成功是动作/契约指标，不是工业预测精度。

## 4. 统计、物理与数据完整性

- 7 天时间块、按 fold 分层配对 Bootstrap（1,000 次）；重复种子/同机制子配置在同一目标时间先平均 SSE，不当作独立观测。
- Holm 按组件/延迟/条件分组，不是全局多重比较；折 2 独立 holdout 统计另存。
- 逐行导出与原始汇总核对：`prediction_audit.csv`；历史 E2 198 个可用运行、v2 迁移 864/864、缺失 3,600/3,600 个运行通过；T0 在 0 标签预算不可用，显示 —。
- 物理范围按项目目标 Si 0–5% 审计；原始基线越界保留计数，v2 工作流稳定输出物理投影。
- MICE 与 KNN 均为固定插补基线；A0 的动作集不包含 MICE，不能把 MICE 作为 A0 已选择动作。

## 5. 图表索引

### Figure 1. Agentic Soft Sensing framework

原稿 Figure 1：六职责统一编排、专业工具与独立准入；外部数据仍阻塞。

![Figure 1. Agentic Soft Sensing framework](figures/fig01_framework.png)

[PNG](figures/fig01_framework.png) · [SVG](figures/fig01_framework.svg) · [PDF](figures/fig01_framework.pdf)

### Figure 2. Capability profile and model/operator matching

原稿 Figure 2：能力画像与契约流程、10 任务×5 方法精确集合矩阵及三项指标点图。

![Figure 2. Capability profile and model/operator matching](figures/fig02_capability.png)

[PNG](figures/fig02_capability.png) · [SVG](figures/fig02_capability.svg) · [PDF](figures/fig02_capability.pdf)

### Figure 3. Transfer budgets and held-out paired effects

原稿 Figure 3：v2 折 2 的 16 个 7 天块配对箱型图、1,000 次 bootstrap 95% 区间及 5% 预算折间/三折 pooled RMSE。

![Figure 3. Transfer budgets and held-out paired effects](figures/fig03_transfer.png)

[PNG](figures/fig03_transfer.png) · [SVG](figures/fig03_transfer.svg) · [PDF](figures/fig03_transfer.pdf)

### Figure 4. Missingness effects versus KNN

原稿 Figure 4：5 机制×4 比例的绝对 RMSE、A0−KNN 有符号差及并列计数；0 分钟 20/20 并列，折 2 120/120 并列。

![Figure 4. Missingness effects versus KNN](figures/fig04_missing_heat.png)

[PNG](figures/fig04_missing_heat.png) · [SVG](figures/fig04_missing_heat.svg) · [PDF](figures/fig04_missing_heat.pdf)

### Figure 5. Controlled diagnosis and uncertainty

原稿 Figure 5：E4 受控诊断 F1、真值/预测事件及不确定性覆盖。

![Figure 5. Controlled diagnosis and uncertainty](figures/fig05_diagnosis.png)

[PNG](figures/fig05_diagnosis.png) · [SVG](figures/fig05_diagnosis.svg) · [PDF](figures/fig05_diagnosis.pdf)

### Figure 6. Lifecycle and causal rollback

原稿 Figure 6：历史 E5 S0–S5 与 v2 受控可恢复偏移；回退后候选曲线为反事实。

![Figure 6. Lifecycle and causal rollback](figures/fig06_lifecycle.png)

[PNG](figures/fig06_lifecycle.png) · [SVG](figures/fig06_lifecycle.svg) · [PDF](figures/fig06_lifecycle.pdf)

### Figure 7. Ablation and operator cost

原稿 Figure 7：合成 A0–A9、历史 E6 生命周期与算子成本；A8 是规则代理，非字面 LLM。

![Figure 7. Ablation and operator cost](figures/fig07_ablation.png)

[PNG](figures/fig07_ablation.png) · [SVG](figures/fig07_ablation.svg) · [PDF](figures/fig07_ablation.pdf)

### Figure S1. Baseline observed versus predicted Si

补充：Phase 1 Ridge 与 Persistence；完整测试集散点、核心区间放大及前 180 个目标的时间序列。

![Figure S1. Baseline observed versus predicted Si](figures/fig08_baseline.png)

[PNG](figures/fig08_baseline.png) · [SVG](figures/fig08_baseline.svg) · [PDF](figures/fig08_baseline.pdf)

### Figure S2. Missingness observed versus predicted Si

补充：折 2、MCAR 30%、seed 42；时间序列、全样本 parity 与核心区间放大。

![Figure S2. Missingness observed versus predicted Si](figures/fig09_missing_predictions.png)

[PNG](figures/fig09_missing_predictions.png) · [SVG](figures/fig09_missing_predictions.svg) · [PDF](figures/fig09_missing_predictions.pdf)

### Figure S3. V2 replay performance and availability

补充：14 次真实工作流回放；最终/稳定模型 RMSE 与可用率。

![Figure S3. V2 replay performance and availability](figures/fig10_replay.png)

[PNG](figures/fig10_replay.png) · [SVG](figures/fig10_replay.svg) · [PDF](figures/fig10_replay.pdf)

### Figure S4. Transfer observed versus predicted Si

补充：折 2、5% 标签预算、seed 42；A0/T1、T0 与 T2 的实测/预测对照。

![Figure S4. Transfer observed versus predicted Si](figures/fig11_transfer_predictions.png)

[PNG](figures/fig11_transfer_predictions.png) · [SVG](figures/fig11_transfer_predictions.svg) · [PDF](figures/fig11_transfer_predictions.pdf)

### Figure S5. Historical E3–E6 observed versus predicted Si

补充：历史 E3、E4、E5、E6 代表场景的前 180 个目标；完整原始预测保留在历史报告。

![Figure S5. Historical E3–E6 observed versus predicted Si](figures/fig12_historical_predictions.png)

[PNG](figures/fig12_historical_predictions.png) · [SVG](figures/fig12_historical_predictions.svg) · [PDF](figures/fig12_historical_predictions.pdf)

### Figure S6. Historical E2 observed versus predicted Si

补充：历史 E2 单切分、5% 标签预算、seed 42；T1 直传、T0 从头、T2 微调与 T6 能力选择；全量原始预测已补导出。

![Figure S6. Historical E2 observed versus predicted Si](figures/fig13_historical_e2.png)

[PNG](figures/fig13_historical_e2.png) · [SVG](figures/fig13_historical_e2.svg) · [PDF](figures/fig13_historical_e2.pdf)

## 6. 产物与复现

- [离线图集 HTML](figures/FIGURE_GALLERY.html) / [13 图合并 PDF](figures/FIGURES.pdf) / [原稿 Table 1–6](TABLES.md)
- [标准化性能表](performance_metrics.csv) / [实测-预测样本](observed_vs_predicted.csv.gz) / [holdout 统计](holdout_statistics.csv) / [逐行核对](prediction_audit.csv) / [运行约束审计](runtime_audit.csv)
- [v2 迁移逐行预测](../agentic_v2/agentic_transfer_predictions.csv.gz) / [v2 缺失逐行预测](../agentic_v2/agentic_missing_predictions.csv.gz) / [v2 回放逐行预测](../agentic_v2/p3_real_predictions.csv.gz)
- [历史 E2 全量逐行预测](historical_e2_test_predictions.csv.gz) / [历史 E3 代表场景](historical_e3_representative.csv.gz) / [历史 E6 代表场景](historical_e6_representative.csv.gz)
- [历史 Phase 1 基线](../phase1/test_predictions.csv) / [E1 检索结果](../agentic_v2/e1/e1_results.json) / [历史 E2 汇总](../phase2/e2_results.json) / [历史 E3 全量](../phase3/e3_test_predictions.csv.gz) / [历史 E4 诊断](../phase4/e4_diagnosis_predictions.csv.gz) / [历史 E5 全量](../phase5/e5_predictions.csv.gz) / [历史 E6 生命周期全量](../phase6/e6_lifecycle_predictions.csv.gz)
- 标准化样本为代表场景；完整 v2 迁移/缺失/回放与历史 E2–E6 原始文件见上列链接。E1 是检索任务，没有数值预测。
- [原稿交叉审查](../RESEARCH_AUDIT.md) / [v2 框架报告](../agentic_v2/AGENTIC_V2_REPORT.md)

```bash
python run.py agentic-real
python run.py agentic-replay
python run.py agentic-evaluate
python -m pytest -q -o addopts=''
```

## 7. 仍未完成与下一步

1. ZJU 外部验证仍阻塞：目标单位、共享特征/测点、传感器时间、标签发布、时区和预测时域未满足；不训练、不合并。
2. 真实故障/专家标注、生产人工审批、跨设备/跨工艺实验仍缺失；不能声称现场安全或泛化。
3. v2 A0 与 KNN/直传在 holdout 并列是当前结果，不应包装成普遍增益；下一步应在独立设备/工艺和更强风险基准上验证。
