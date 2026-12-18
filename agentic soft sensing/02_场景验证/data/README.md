# Agentic Soft Sensing：已下载公开数据

本目录保存了两个高炉铁水硅含量相关的公开数据来源。均为论文或数据仓库所链接的官方文件；原始数据未改写。两个来源不是同一设备或同一数据集，不能直接合并。

| 来源 | 原始文件 | 实际核验 | 使用限制 |
|---|---|---|---|
| Mendeley / Vladimir Trofimov | `blast_furnace_mendeley/6d7jbc7tb5_v1.zip` | 主数据 29,602 条小时过程记录、16,589 条 Si 标签；另有 200 条过程记录及 127 条 Si 标签的标注子集，完全重合 | 数据 **CC BY 4.0**；注明作者、标题、DOI；说明文章另有 CC BY-NC 4.0 |
| 浙江大学 / Yan 等 | `ironmaking_zju/raw/dataset_with_timestamp.xlsx` | 4,388 条带时间戳记录、19 个过程变量、`Fomer SI` 和目标 `SI`；另附仓库模型使用的 CSV 子集 | 仓库声明**仅限研究，不得商业使用**；请引用论文 |

## 使用建议

1. 先用 Mendeley 作为较长时间跨度的时间外迁移、受控缺失和风险评估数据；第二工作簿是第一工作簿的标注子集，不是新增样本。
2. 华南数据可作为另一独立来源探索；其 `Fomer SI`/CSV `last` 未明确生成方式和可用时间，不应直接当作上一时刻真实标签。变量单位、标签语义与时间可用性也需核实。
3. 两个来源的设备、变量、时间和标签口径不同，不能直接混合训练；若进行跨设备迁移，应单独验证变量语义和数据可用性。
4. 原始下载文件、来源、许可和校验值分别记录在各子目录的 `README.md`、`manifest.json` 和 `SHA256SUMS.txt` 中。

## 官方来源

- Mendeley：Vladimir Trofimov, *Process data collected by blast-furnace sensors*, v1, DOI `10.17632/6d7jbc7tb5.1`，https://data.mendeley.com/datasets/6d7jbc7tb5/1
- 浙江大学：Yan et al., *A Survey of Data-Driven Soft Sensing in Ironmaking System: Research Status and Opportunities*, DOI `10.1021/acsomega.4c01254`，https://pmc.ncbi.nlm.nih.gov/articles/PMC11191081/ ；仓库：https://github.com/ylkyc/ironmaking-zju

本目录中的 README、manifest 和变量索引为本次下载整理，不是原始数据的一部分。未执行仓库代码，未训练模型，未修改原始数据。
