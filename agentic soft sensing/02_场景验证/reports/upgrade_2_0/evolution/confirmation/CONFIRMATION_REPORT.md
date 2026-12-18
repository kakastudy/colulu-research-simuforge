# Agentic Soft Sensing 2.1：冻结策略的独立合成种子复核

运行时间：`2026-12-16T06:20:00.286301+00:00`；后端：`auto`；耗时：`5.471` 秒。

> 证据边界：这是同一已冻结策略在全新合成种子上的复核，不是独立真实数据集、跨设备或现场确认。没有访问真实数据、外层验证或最终测试；历史报告未覆盖。

## 1. 冻结与复核协议

- 原运行：`2026-12-16T05:49:30.422039+00:00`，种子 `[101, 102, 103]`，反馈 `18` 行。
- 复核种子：`[201, 202, 203, 204, 205]`，与原种子不重叠；反馈 `30` 行，运行 `30` 行。
- 政策、特征预算、门控、运行阈值、合成行数与原运行一致；复核种子不参与策略修订。
- 冻结策略：`stable_fallback_v2`；配置 SHA：`34dcbd93e3af68bb20912b3ad73aa5489ad4b6ecab768e6ffcd7c8fe54f0b6b2`；核心策略指纹：`a81a89b7a8cdefd5eefacb32e093b9192857528ab2af753790264223fe7ab0f2`。
- 原始结果只读：`../synthetic_results.json`；参考报告：`../EVOLUTION_REPORT.md`。原始与复核种子不是配对样本；图中 SD 仅描述种子离散度。

## 2. 合成反馈复核

| 场景 | 原 F3 | 复核 F3 | 原 PLS | 复核 PLS | 原 F0 | 复核 F0 | 原 A8 | 复核 A8 | 复核非回退 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| clean | 0.0780 | 0.0785 | 0.0780 | 0.0786 | 0.0794 | 0.0813 | 0.0780 | 0.0787 | 1/5 |
| lag_hidden | 0.0805 | 0.0810 | 0.7479 | 0.7175 | 0.1464 | 0.1468 | 0.0780 | 0.0787 | 5/5 |
| missing_sensor | 0.2846 | 0.3103 | 0.4630 | 0.4545 | 0.2853 | 0.3102 | 0.4630 | 0.4545 | 5/5 |
| sensor_noise | 0.3966 | 0.4080 | 0.5055 | 0.5071 | 0.3965 | 0.4030 | 0.5056 | 0.5071 | 5/5 |
| label_noise | 0.8833 | 0.9129 | 0.8833 | 0.9129 | 0.8874 | 0.9156 | 0.8832 | 0.9129 | 0/5 |
| regime_change | 1.6046 | 1.6062 | 1.6046 | 1.6062 | 1.6051 | 1.6063 | 1.6047 | 1.6062 | 0/5 |

| 场景 | 原 F1 | 复核 F1 | 原 F2 | 复核 F2 | 复核 F3−F0 平均 | F3 胜 F0 | 复核 F3−A8 平均 | F3 胜 A8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| clean | 0.0794 | 0.0793 | 0.0782 | 0.0785 | -0.0028 | 5/5 | -0.0001 | 5/5 |
| lag_hidden | 0.0805 | 0.0810 | 0.2373 | 0.3139 | -0.0659 | 5/5 | 0.0023 | 0/5 |
| missing_sensor | 0.2846 | 0.3103 | 0.4316 | 0.4224 | 0.0001 | 1/5 | -0.1442 | 5/5 |
| sensor_noise | 0.3966 | 0.4080 | 0.4075 | 0.4301 | 0.0050 | 0/5 | -0.0991 | 5/5 |
| label_noise | 0.8884 | 0.9136 | 0.8838 | 0.9140 | -0.0027 | 5/5 | 0.0000 | 2/5 |
| regime_change | 1.6054 | 1.6063 | 1.6047 | 1.6044 | -0.0001 | 3/5 | 0.0000 | 1/5 |

负控制 `clean`、`label_noise`、`regime_change` 保留；`lag_hidden` 检验特征发现，`missing_sensor` 与 `sensor_noise` 检验因果滚动特征。F2 混合不因复核而被隐藏；F3 不优于 A8 时也明确保留。

### 2.1 关键复核结论

- `clean` 负控制非回退 1/5；例外：seed 202: F2_hybrid_w100。这说明门控并非 100% 保守，不能把微小差异解释为普遍收益。
- `lag_hidden`：F3−F0 平均 -0.0659，F3 胜 5/5；F3−A8 平均 0.0023，F3 胜 0/5。固定规则仍是必须保留的强对照。
- `missing_sensor`：F3−F0 平均 0.0001，F3 胜 1/5；`sensor_noise`：F3−F0 平均 0.0050，F3 胜 0/5。不能据此宣称残差排序独有收益。
- `label_noise` 与 `regime_change` 分别非回退 0/5 与 0/5；负控制保持回退。

## 3. 运行门控复核

| 场景 | 延迟 | 原旧错误行 | 复核旧错误行 | 原新错误行 | 复核新错误行 | 复核准入 | 复核回退 | 复核拒绝 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wrong | 0 | 20.0 | 20.0 | 0.0 | 0.0 | 0 | 0 | 5 |
| wrong | 3 | 22.0 | 22.0 | 0.0 | 0.0 | 0 | 0 | 5 |
| wrong | 6 | 25.0 | 25.0 | 0.0 | 0.0 | 0 | 0 | 5 |
| good_then_bad | 0 | 8.0 | 7.6 | 8.0 | 7.6 | 5 | 5 | 0 |
| good_then_bad | 3 | 10.0 | 9.6 | 10.0 | 9.6 | 5 | 5 | 0 |
| good_then_bad | 6 | 13.0 | 12.6 | 13.0 | 12.6 | 5 | 5 | 0 |

`wrong` 场景检验影子拒绝；`good_then_bad` 检验已准入好候选后来变坏后的因果回退。后者仍可能在标签发布前出现错误输出，不能把影子优先解释为零风险。

## 4. 图表

### fig01_feedback_confirmation

原三种子与新五种子的反馈对照、F3 相对 F0/A8 的逐种子差异。

![fig01_feedback_confirmation](figures/fig01_feedback_confirmation.png)

[SVG](figures/fig01_feedback_confirmation.svg) · [PDF](figures/fig01_feedback_confirmation.pdf)

### fig02_runtime_confirmation

错误更新拒绝、好候选后续错误回退与证据边界。

![fig02_runtime_confirmation](figures/fig02_runtime_confirmation.png)

[SVG](figures/fig02_runtime_confirmation.svg) · [PDF](figures/fig02_runtime_confirmation.pdf)

[离线图集](figures/FIGURE_GALLERY.html) · [合并 PDF](figures/FIGURES.pdf)

## 5. 工件与复现

```bash
python run.py discovery-confirmation --seeds 201,202,203,204,205 --backend auto
```

- `confirmation_results.json`：完整复核结果与冻结指纹。
- `feedback_summary.csv`、`selection_summary.csv`、`paired_summary.csv`：原/复核汇总、选择与配对差异。
- `runtime_summary.csv`、`feedback_seed_rows.csv`、`runtime_seed_rows.csv`：运行与逐种子明细。
- `manifest.json`、`knowledge.json`：只读参考、策略指纹与独立知识库状态。

真实跨设备/现场安全、LLM 收益仍未验证；本复核不改变原真实嵌套结论，也不重新打开外层数据。
