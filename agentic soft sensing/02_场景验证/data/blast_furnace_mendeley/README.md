# 高炉铁水硅含量公开数据：Mendeley / Trofimov

## 来源与许可

- 数据名称：*Process data collected by blast-furnace sensors*
- 作者/贡献者：Vladimir Trofimov
- 版本：v1；发布：2025-09-15
- DOI：`10.17632/6d7jbc7tb5.1`
- 数据页：https://data.mendeley.com/datasets/6d7jbc7tb5/1
- 官方下载：https://data.mendeley.com/public-api/zip/6d7jbc7tb5/download/1
- 数据许可：**CC BY 4.0**，https://creativecommons.org/licenses/by/4.0/ ；使用时注明作者、数据标题、DOI，并说明改动（如有）。
- 数据说明文章：Trofimov, V. B. (2025). *Data collected by blast-furnace sensors*. Data in Brief, 63, 112159. DOI: `10.1016/j.dib.2025.112159`，https://pmc.ncbi.nlm.nih.gov/articles/PMC12557490/ 。**文章许可为 CC BY-NC 4.0，与数据仓库的 CC BY 4.0 不同。**
- 说明文章给出的来源：俄罗斯 EVRAZ ZSMK（West-Siberian Metal Plant），单座高炉；不能据此声称跨设备泛化。

## 文件

| 文件 | 说明 |
|---|---|
| `6d7jbc7tb5_v1.zip` | 官方原始压缩包，6,759,977 字节；ZIP CRC 校验通过 |
| `raw/1_blast_furnace_data_first_dataset.xlsx` | 主数据，原始未修改；6,837,249 字节 |
| `raw/2_blast_furnace_data_second_dataset.xlsx` | 主数据的标注子集，原始未修改；58,338 字节 |
| `raw/3_attribute_information.txt` | 官方变量说明，原始未修改；949 字节，原文件为 Windows-1252 兼容编码 |
| `data_dictionary.csv` | 从官方变量说明提取的 UTF-8 CSV，便于预览；共 29 个符号 |
| `manifest.json` | 来源、许可、文件大小、SHA-256、工作表结构及检查结果 |
| `SHA256SUMS.txt` | 官方 ZIP 和解压出的原始文件的本地 SHA-256；在本目录运行 `sha256sum -c SHA256SUMS.txt` |

## 实际核验的数据结构

| 工作簿/工作表 | 有效行数 | 时间范围 | 备注 |
|---|---:|---|---|
| 第一工作簿 `data` | 29,602 | 2013-01-01 00:00 至 2016-05-18 09:00 | 27 个过程变量＋`dt`；相邻记录均间隔 1 小时；无重复时间 |
| 第一工作簿 `Si` | 16,589 | 2013-01-01 00:55 至 2016-05-11 08:50 | 非均匀时刻的 Si 化验记录；`dt`、`Si`；无重复时间 |
| 第二工作簿 `data` | 200 | 2013-05-11 00:00 至 2016-03-24 16:00 | 与第一工作簿同字段，加 `State of blast furnace`；8 类，每类 25 行 |
| 第二工作簿 `Si` | 127 | 2013-05-11 00:15 至 2016-03-24 17:35 | 同字段加 `State of blast furnace`；8 类 |

- 第一工作簿有 `symbols`、`data`、`Si` 三个工作表；第二工作簿同样有这三个工作表。
- `symbols` 共 29 条（`dt`、27 个过程变量、`Si`）。其中 26 个传感器变量及计算变量 `R`（矿焦比），共 27 个过程变量；Si 是单独的化验目标。
- 经过检查，第二工作簿的 200 条 `data` 和 127 条 `Si` 全部与第一工作簿的相同时间记录逐值相等。**它是标注子集，不是另一座高炉，不应与第一工作簿合并当作新增样本。**
- 文章文字提到九类工况，但下载文件实际出现 **8 类**：`normal run`、`central run`、`top burden hanging`、`bottom burden hanging`、`peripheral run`、`channeling`、`hot run`、`cold run`；未出现 `tight run`。
- 主数据有意义列中未发现空值。注意：工作表另有完全空白的尾列，核验时不计入有效列；没有空值不等于没有异常或传感器故障。主数据 `Si` 范围为 0.00–4.32%，其中 16 条为 0；不应未经工艺确认直接删除或改写。

## 使用边界与防泄漏

- Si 标签时间不是整点，且最后一条早于过程数据末尾约 7 天；过程数据不等于 29,602 条已标注样本。应按实际可用标签构建监督任务。
- 未发现单独的化验采样时间、结果生成时间、实际可用时间或时区字段。`dt` 仅描述为 date and time；不要把标签时间自动当作报告可用时间。若用历史 Si 作输入，应仅用决策时刻已经可用的历史标签，并明确延迟假设。
- 这个公开数据不是用户此前提到的私有高炉数据，也不能单独验证跨设备或跨工艺迁移。可用于时间外迁移、受控缺失、风险和生命周期离线回放；实际传感器故障需要另外的事件记录。
- 研究时建议保留原始文件，清洗/对齐/建模输出单独保存，避免覆盖官方数据。

## 建议引用

Trofimov, V. (2025). *Process data collected by blast-furnace sensors* (Version 1) [Data set]. Mendeley Data. https://doi.org/10.17632/6d7jbc7tb5.1
