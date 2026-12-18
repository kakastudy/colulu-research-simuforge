# P3-B：真实外部验证准备与证据清单

- 证据类型：`public_source_and_local_audit_only`。源：`mendeley_blast_furnace`；目标：`zju_ironmaking`。
- 门控状态：`blocked`；执行授权：`False`；跨设备运行：`False`；跨工艺运行：`False`。
- 阻塞项：target_units, feature_mapping, sensor_timestamp_semantics, label_release_protocol, timezone, horizon_alignment；警告：former_si_if_used。
- 本命令只做公开证据整理、原始数据审计和门控；即使门控未来通过，它本身也不训练、不合并、不执行外部实验。

## 门控与已验证事实

| 检查 | 状态 | 必需 | 说明 |
|---|---|---|---|
| `distinct_assets` | `pass` | 是 | 源与目标必须为不同资产；同一资产的时间块不构成跨设备证据。 |
| `process_identity` | `pass` | 是 | 必须识别工艺类型，以区分跨设备与跨工艺。 |
| `target_semantics` | `pass` | 是 | 需有显式证据验证目标语义；相似列名或未经验证的相同 ID 不够。 |
| `target_units` | `blocked` | 是 | 双方目标单位必须已知且相同，或有明确且验证过的转换。 |
| `feature_mapping` | `blocked` | 是 | 共享特征需达到配置阈值，并验证语义、单位和测点；名称本身不够。 |
| `sensor_timestamp_semantics` | `blocked` | 是 | 双方传感器时间戳含义与可用时间必须验证；不能把假设当作事实。 |
| `label_release_protocol` | `blocked` | 是 | 双方需实际实验室发布时间，或明确批准的因果可用性协议。 |
| `timezone` | `blocked` | 是 | 双方时区必须已知，使用 IANA/UTC 或明确偏移。 |
| `horizon_alignment` | `blocked` | 是 | 双方预测时域须为正数且对齐，或提供明确转换协议。 |
| `minimum_rows` | `pass` | 是 | 外部目标数据需满足最少行数，之后才能时间切分。 |
| `chronology` | `pass` | 是 | 时间戳必须唯一且按时间排序。 |
| `file_integrity` | `pass` | 是 | 目标原始文件哈希必须匹配；若提供源审计，源哈希也须匹配。 |
| `license` | `pass` | 是 | 目标许可必须已知并明确允许研究使用；不代表商业许可。 |
| `former_si_if_used` | `warning` | 否 | 若使用历史标签特征，必须验证构造与因果可用性。 |

| 结论 | 状态 | 说明 | 证据 ID |
|---|---|---|---|
| `target_semantics` | `verified_target_kind_only` | ZJU 的 SI 与 Mendeley 的 Si 均可识别为铁水硅含量；这不验证化验方法、单位或尺度、采样口径及发布时间。 | zju_repository, zju_survey, zju_svr_code, zju_local_audit, mendeley_dictionary |
| `target_units` | `unverified` | Mendeley Si 明确为百分比；ZJU SI 的数值单位或尺度在原始工作簿、字典及已检查的官方代码中未声明。不能根据数值范围或 0.1 命中率阈值推断百分比。 | zju_local_audit, zju_svr_code, mendeley_dictionary |
| `timestamp_semantics` | `unverified` | ZJU 的“化验时间”仅指化验/实验室时间，未区分采样与结果发布；Mendeley dt 仅为日期和时间，把时间戳当作可用时间仍是未经验证的单资产假设。 | zju_local_audit, mendeley_dictionary, mendeley_paper |
| `label_release` | `unverified` | 两套数据均未提供逐行实验室结果发布时间或已批准的可用性协议。Mendeley 的 0/120 分钟是显式假设，不是观测延迟；ZJU 不得默认继承。 | zju_local_audit, mendeley_dictionary, mendeley_paper |
| `timezone` | `unverified` | 两套数据均未声明时区；不能根据工厂地理位置或工作簿时间戳推断。 | zju_local_audit, mendeley_dictionary |
| `horizon` | `unverified` | Mendeley 基准的预测时域为 60 分钟；ZJU 发布数据或已检查的示例代码未定义预测起点与目标时域。上游训练/测试切分不等于预测时域。 | zju_local_audit, zju_svr_code |
| `former_si` | `excluded_unverified` | Fomer SI 等于 CSV 的 last，但 4387 次比较中均不等于上一行 SI，也不等于当前 SI；构造与因果可用性未知，排除在候选输入之外。 | zju_local_audit |
| `feature_mapping` | `candidates_only` | 候选字段只用于调查；ZJU 特征单位及跨资产测点等价性均未验证，当前公开证据未提供已验证共享特征。 | zju_local_audit, mendeley_dictionary, mendeley_paper |
| `asset_identity` | `distinct_sites_exact_zju_furnace_id_unreported` | Mendeley 报告俄罗斯 EVRAZ ZSMK；ZJU 报告华南钢铁厂但未提供高炉编号。不同地点支持资产不同，不支持跨工艺声称；两者均为高炉。 | zju_repository, zju_local_audit, mendeley_paper |

## 公开/本地证据

| 证据 | 类型 | 发现 | 本地定位 |
|---|---|---|---|
| [zju_repository](https://github.com/ylkyc/ironmaking-zju) | `official_repository` | 官方 README 声明数据经许可采集自华南一家钢铁厂；数据与代码仅供研究，不得用于商业目的。 | `../data/ironmaking_zju/raw/upstream_README.md` |
| [zju_survey](https://pmc.ncbi.nlm.nih.gov/articles/PMC11191081/) | `peer_reviewed_publication` | 论文将 SI 定义为铁水硅含量，并把真实硅含量数据集链接到该仓库；未提供发布文件的字段单位、传感器可用时间、标签发布时间、时区或预测时域。 | — |
| [zju_svr_code](https://raw.githubusercontent.com/ylkyc/ironmaking-zju/16b976a7239b66a7bd4e4166a0a969026cf1c0cb/Si_prediction/01%20SVR/SVR.py) | `official_repository_code` | 示例代码将 CSV 最后一列作为回归目标，本地表头为 SI；命中率阈值 0.1 未声明物理单位，不能作为单位证据。 | — |
| `zju_local_audit` | `local_raw_workbook_and_dictionary` | 工作簿有 4388 行、时间唯一且有序，含 19 个过程字段、Fomer SI 和 SI；字段单位、传感器可用时间和实验室标签发布时间未说明。CSV 是 12 列子集，不是独立样本。 | `../data/ironmaking_zju/README.md`, `../data/ironmaking_zju/data_dictionary.csv`, `../data/ironmaking_zju/manifest.json` |
| [mendeley_dictionary](https://data.mendeley.com/datasets/6d7jbc7tb5/1) | `official_attribute_dictionary` | 官方字典明确铁水 Si 单位为百分比，并给出 26 个传感器变量的单位；R 仅称为矿焦比，未明确数值单位或比例基准。dt 仅描述为日期和时间。 | `../data/blast_furnace_mendeley/data_dictionary.csv` |
| [mendeley_paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC12557490/) | `data_description_publication` | 数据来自俄罗斯新库兹涅茨克 EVRAZ ZSMK；铁水 Si 由工厂实验室测定。文章将 R 描述为每吨焦炭对应的含铁组分质量，但未明确发布表中 R 的数值单位或比例基准；也未提供逐行标签发布时间或时区。 | — |

## 候选特征（不是验证映射）

- 配置阈值：至少 3 个已验证共享特征；门控实际计数：0。以下仅为按名称提出的调查候选，不进入 `verified_feature_mapping`。

| Mendeley | ZJU | 状态 | 未解决问题 |
|---|---|---|---|
| Tc | Cold blast temperature | `candidate` | 仅名称层面相似；ZJU 单位与跨资产测点位置未验证。 |
| Th | Hot blast temperature | `candidate` | 仅名称层面相似；ZJU 单位与跨资产测点位置未验证。 |
| Pc | Cold blast pressure | `candidate` | 仅名称层面相似；ZJU 单位、表压/绝压口径与测点位置未验证。 |
| Ph | Hot blast pressure | `candidate` | 仅名称层面相似；ZJU 单位、表压/绝压口径与测点位置未验证。 |
| Pt | Top gas pressure | `candidate` | 仅名称层面相似；ZJU 单位、表压/绝压口径与测点位置未验证。 |
| dP | Total pressure drop | `candidate` | 仅名称层面相似；压差参考端点、ZJU 单位与测点位置未验证。 |
| Fo | Enriching oxygen flow | `candidate` | 仅名称层面相似；ZJU 单位、流量参考条件与测点位置未验证。 |
| Fb | Cold blast flow | `ambiguous` | Mendeley 仅称为鼓风流量，未说明它是否与冷风流量为同一测点。 |
| Tt1-Tt4 | Top temperature | `ambiguous` | Mendeley 有四个炉顶气体温度传感器，ZJU 只有一个字段；聚合方式和安装位置未确定。 |
| — | Fomer SI | `excluded` | 不等于上一行 SI；构造与因果可用性未知，不映射为 last_si。 |

## 开放问题 / 待确认材料

| 项目 | 负责人 | 需要提供 | 对应门控 |
|---|---|---|---|
| `target_unit` | ZJU 数据负责人 / 实验室协议负责人 | 确认 SI 的单位与尺度（如百分比或分数）、化验方法及样本代表性；如需转换，提供验证过的转换协议。 | target_units |
| `shared_features` | ZJU 工艺 / 数据负责人 | 验证至少三个共享特征，提供源/目标字段、语义 ID、双方单位、测点位置及等价性或转换证据；现有七个候选均未验证。 | feature_mapping |
| `sensor_time` | 两资产数据负责人 | 明确传感器时间戳含义、测量/聚合窗口及最早系统可用时间，并确认是否存在前向填充或回填。 | sensor_timestamp_semantics |
| `label_time` | 两资产实验室 / 数据负责人 | 提供采样时间、结果生成/发布时间及预测起点可用性；若缺失，需明确批准因果可用性协议。不得用未批准的 Mendeley 延迟假设替代 ZJU。 | label_release_protocol |
| `timezone_horizon` | 两资产数据负责人 | 提供 IANA 时区或明确偏移，并定义/对齐预测起点与时域。Mendeley 基准为 60 分钟；ZJU 时域未知。 | timezone, horizon_alignment |
| `former_si` | ZJU 数据负责人 | 除非明确记录构造及可用时间，否则继续排除；不要当作上一行 SI 或因果标签特征。 | former_si_if_used |

## 证据边界

- ZJU 与 Mendeley 的目标均已能识别为铁水硅含量；这只验证目标种类，不验证单位、采样/化验口径或发布时间。
- ZJU `Fomer SI` 不是上一行 `SI`，也不等于当前 `SI`；未验证构造/可用性，默认排除。
- Mendeley `latest__R` / `mean6h__R` 的单位仍显式未知；不能将文章中的描述直接当作数值单位或比例基准。
- 标签延迟 0/120 分钟仅是 Mendeley 单资产实验假设；不能推断为 ZJU 的发布时间。两套数据不能直接合并。
- 不声称跨设备或跨工艺泛化；也没有配置字面 LLM 对照。
