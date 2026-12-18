# 高炉铁水硅含量公开数据：浙江大学 / Yan 等

## 来源与使用限制

- 仓库：`ylkyc/ironmaking-zju`，https://github.com/ylkyc/ironmaking-zju
- 下载固定提交：`16b976a7239b66a7bd4e4166a0a969026cf1c0cb`（2024-06-29）
- 对应论文：Yan, F., Kong, L., Li, Y., Zhang, H., Yang, C., & Chai, L. (2024). *A Survey of Data-Driven Soft Sensing in Ironmaking System: Research Status and Opportunities*. ACS Omega, 9(24), 25539–25554. DOI：`10.1021/acsomega.4c01254`，https://pmc.ncbi.nlm.nih.gov/articles/PMC11191081/
- 仓库 README 声明数据经许可采集自华南一家钢铁厂；版权归浙江大学 Feng Yan、Liyuan Kong、Yanrui Li。
- **使用限制：仓库明确写明数据和代码仅用于研究，不得用于商业目的。** GitHub 未检测到标准 LICENSE 文件；不要将其当作 CC BY 或其他许可。使用时注明作者并引用上述论文；原始使用声明已保存为 `raw/upstream_README.md`。

## 文件

| 文件 | 说明 |
|---|---|
| `raw/dataset_with_timestamp.xlsx` | 仓库 `Si_prediction/original data/` 下的带时间戳工作簿，原样保存；1,119,581 字节 |
| `raw/dataset_svr_copy.csv` | 仓库 `Si_prediction/01 SVR/dataset.csv` 原样保存；594,686 字节。8 个模型目录中的同名 CSV Git blob SHA 完全相同，故仅下载一份 |
| `raw/upstream_README.md` | 仓库原始 README，保留使用限制与署名；1,494 字节 |
| `data_dictionary.csv` | 基于实际表头整理的 UTF-8 变量索引；对缺失的单位、历史字段定义不作猜测 |
| `manifest.json` | 来源、固定提交、SHA-256、工作表结构、字段映射与检查结果 |
| `SHA256SUMS.txt` | 原始下载文件的 SHA-256；在本目录运行 `sha256sum -c SHA256SUMS.txt` |

## 实际核验的数据结构

- 工作簿只有一个工作表：`3212-7759_filtter_isolation_rem`。
- 共 **4,388 行、22 列**：`化验时间`、19 个过程变量、`Fomer SI`、目标 `SI`。
- 时间范围：**2021-05-12 17:56:25 至 2021-08-06 21:52:01**；时间严格递增，无重复；相邻间隔不均匀，最小 1 秒，最大 1 天 8 小时 36 分 33 秒。
- 工作簿及 CSV 中所有有效列均无空值；目标 `SI` 范围为 **0.174–0.957**，无零值。
- CSV 为工作簿的 12 列子集：10 个过程变量、`last`、`SI`，所有 4,388 行与对应工作簿列一致（浮点精度差异不超过 `1e-12`）；不含时间戳。它不是额外样本。
- CSV 的 `last` 与工作簿 `Fomer SI` 一致。**`Fomer SI` 与上一行 `SI` 在 4,387 次比较中均不相等，也不等于同一行 `SI`。** 它可能是历史/加工特征，但生成规则和可用时间未说明；不能直接当作上一时刻真实标签，更不能默认可作为预测输入。
- 工作表名称含 `filtter_isolation_rem`；仓库虽称其为原始数据，但文件可能经过筛选/清洗。未发现变量单位、时区、化验采样与结果发布时间等独立说明。`化验时间` 是原表名，不能自动理解成报告发布时间。

## 与 Mendeley 数据的关系

- 两者来自不同地点/来源：本数据来自华南钢铁厂，Mendeley 数据来源为俄罗斯 EVRAZ ZSMK；时间范围也不同。它们可以分别作为独立数据来源进行探索。
- **不能直接合并或声称已验证跨设备迁移。** 变量命名、单位、采样及标签口径可能不同；需先建立映射、对齐时间和标签可用性。
- 建议使用带时间戳的工作簿做时间外划分；CSV 可作上游模型输入的对照，不宜代替工作簿做时间切分或独立数据集。

## 建议引用

Yan, F., Kong, L., Li, Y., Zhang, H., Yang, C., & Chai, L. (2024). A Survey of Data-Driven Soft Sensing in Ironmaking System: Research Status and Opportunities. *ACS Omega, 9*(24), 25539–25554. https://doi.org/10.1021/acsomega.4c01254
