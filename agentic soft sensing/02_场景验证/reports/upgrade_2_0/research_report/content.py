"""Chinese V2.0 research-report content, sourced from frozen historical artifacts."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FORMAL = json.loads((ROOT / 'results.json').read_text())
MATRIX = json.loads((ROOT / 'full_matrix' / 'matrix_results.json').read_text())
AUDIT = json.loads((ROOT / 'validation_audit.json').read_text())


def f(x: float, n: int = 4) -> str:
    return f'{x:.{n}f}'


def formal(lag: int) -> dict:
    return next(x for x in FORMAL['real']['rows'] if x['release_lag_minutes'] == lag)


def nested(lag: int, fold: str) -> dict:
    return next(x for x in MATRIX['real']['rows'] if x['release_lag_minutes'] == lag and x['fold'] == fold)


def nested_rmse(lag: int, fold: str, key: str) -> float:
    value = nested(lag,fold)['strategies'][key]['holdout_rmse']
    return value['mean'] if isinstance(value,dict) else value


def fixed(lag: int, candidate: str) -> dict:
    return next(x for x in FORMAL['real']['test'] if x['release_lag_minutes'] == lag and x['candidate_id'] == candidate)


def smean(group: str, method: str, scenario: str | None = None) -> float:
    rows = MATRIX['synthetic'][group]['rows']
    if scenario:
        rows = [x for x in rows if x['scenario'] == scenario]
    return sum(x['methods'][method]['test']['rmse'] if group == 'E4' else x['methods'][method]['metrics']['rmse'] for x in rows) / len(rows)


def event(scenario: str, key: str) -> str:
    values = [x['event_metrics'][key] for x in MATRIX['synthetic']['E5']['rows'] if x['scenario'] == scenario and x['event_metrics'][key] is not None]
    return f(sum(values) / len(values), 4) if values else '—'


def transfer(scenario: str, budget: int, method: str) -> str:
    values = [x['methods'][method]['rmse'] for x in MATRIX['synthetic']['E6']['rows'] if x['scenario'] == scenario and x['target_label_budget'] == budget and method in x['methods']]
    return f(sum(values) / len(values), 4) if values else '—'


def runtime(delay: int, method: str) -> str:
    values = [x['methods'][method]['rmse'] for x in MATRIX['synthetic']['E7']['rows'] if x['label_delay_rows'] == delay]
    return f(sum(values) / len(values), 4)


def real_runtime(lag: int, fold: str, method: str) -> str:
    x = next(x for x in MATRIX['real']['E7'] if x['release_lag_minutes'] == lag and x['fold'] == fold)
    return f(x['methods'][method]['rmse'])


def real_gate(lag: int, fold: str) -> dict:
    return next(x for x in MATRIX['real']['E7'] if x['release_lag_minutes'] == lag and x['fold'] == fold)['gate']


def real_e6(lag: int, fold: str, method: str) -> str:
    x = next(x for x in MATRIX['real']['E6'] if x['release_lag_minutes'] == lag and x['fold'] == fold)
    return f(x['methods'][method]['rmse'])


def ablation(method: str) -> str:
    xs = MATRIX['synthetic']['E8']['rows']
    return f(sum(x[method]['test']['rmse'] for x in xs) / len(xs), 4)


def intervention(scenario: str, field: str) -> str:
    rows = [x for x in MATRIX['synthetic']['E1']['interventions']['rows'] if x['scenario'] == scenario]
    return f(sum(x[field]['test']['rmse'] for x in rows) / len(rows), 4)


def p(text: str) -> dict:
    return {'type': 'p', 'text': text}


def note(text: str) -> dict:
    return {'type': 'note', 'text': text}


def callout(title: str, text: str, tone: str = 'info') -> dict:
    return {'type': 'callout', 'title': title, 'text': text, 'tone': tone}


def table(headers: list[str], rows: list[list[str]], widths: list[int] | None = None, caption: str = '') -> dict:
    return {'type': 'table', 'headers': headers, 'rows': rows, 'widths': widths, 'caption': caption}


def figure(key: str, caption: str, source: str) -> dict:
    return {'type': 'figure', 'key': key, 'caption': caption, 'source': source}


def bullets(items: list[str]) -> dict:
    return {'type': 'bullets', 'items': items}


def code(text: str) -> dict:
    return {'type': 'code', 'text': text}


TITLE = 'Agentic Soft Sensing 2.0'
SUBTITLE = '研发报告：自主发现、能力迁移与安全演进'
REPORT_ID = 'ASS-2.0-RD / 01'

SECTIONS = [
    {
        'id': 'summary', 'number': '01', 'title': '执行摘要与证据层级', 'kicker': '结论先行 / EVIDENCE FIRST',
        'blocks': [
            p('V2.0 将软测量研究从“模型管理与迁移”扩展为“能力自主发现、构建、迁移与演进”。本报告整合历史正式运行及独立的完整对比/消融矩阵；不重跑旧最终测试，不覆盖原始成果。范围是研究版体系与证据，不是生产部署批准。'),
            callout('核心结论', '体系、工具、资产与独立门控已实现并可追溯；真实 Agent 未稳定优于固定 PLS、人工、外部 FLAML 或固定规则。0 分钟外层测试相对历史 PLS 有局部改善，但 120 分钟及嵌套结果不能支持普遍收益。', 'warning'),
            table(['证据层级', '使用的数据与评价范围', '可支持的判断'], [
                ['真实外层', 'Mendeley 单资产；原始 70/15/15 时间切分，冻结最终测试', '0/120 分钟下的独立时间外性能；不代表跨设备或现场'],
                ['真实嵌套', '仅原始 70% 训练段内的两个扩展窗口；未来 holdout 不重叠', '同设备时间切分下的对照、消融及受控缺失/错误更新'],
                ['合成/受控', '已知真值、可观测合成工况、人工注入故障；种子 101/102/103', '检验工具、策略及回退机制；不能外推工业因果或现场安全'],
            ], [18, 47, 35], '表 1　证据层级与结论边界'),
            table(['关键指标', '历史正式最终测试（0 / 120 分钟）', '完整矩阵（嵌套真实）'], [
                ['Agent RMSE', f'{f(formal(0)["strategies"]["agent"]["test_rmse"]["mean"])} / {f(formal(120)["strategies"]["agent"]["test_rmse"]["mean"])}', 'A0 在 0/4 折优于固定 PLS；1/4 优于 FLAML；2/4 优于固定规则'],
                ['固定 PLS RMSE', f'{f(fixed(0,"fixed_pls")["rmse"])} / {f(fixed(120,"fixed_pls")["rmse"])}', '历史参考；与 A0 的比较不等于研发门控的固定强基线'],
                ['门控与安全', '0 分钟 shadow_only；120 分钟 keep_baseline；均不授权部署', '真实受控错误更新 4/4 回退；错误输出仍非零'],
            ], [20, 39, 41], '表 2　关键结果速览'),
            note('本报告不将 2.1 反馈闭环或其独立种子复核混入 2.0 主结论。历史 E1–E6 与 2.0 E1–E8 编号不同；下文一律使用 2.0 定义。'),
        ],
    },
    {
        'id': 'architecture', 'number': '02', 'title': '体系架构与工程实现', 'kicker': 'ARCHITECTURE / 可编排、可验证、可回退',
        'blocks': [
            p('采用“一个 Orchestrator + 专业角色/工具 + 独立验证器”结构。规划器只提出白名单假设与预算，确定性工具执行数值计算；独立验证器是强制最后节点，不能由规划器关闭。角色可以由本地模块实现，不要求九个 LLM。'),
            figure('architecture', '图 1　V2.0 角色分工、能力资产与独立治理', '依据：full_matrix/architecture.json、trace.jsonl；角色图为本报告重绘'),
            table(['模块/角色', '实现内容', '证据边界'], [
                ['Orchestrator / Data', '预算、调度；数据契约、时间与标签可用性', '默认本地状态图；不发送工业行/标签'],
                ['Predictability / Feature', '质量、残差时序、关联；白名单时滞/滚窗/差分/工艺假设', '关联不是因果；训练排序、验证选择'],
                ['Model / Process Knowledge', '固定、人工、外部 FLAML、Agent；算子与约束版本化', '工艺关系来自数据字典或假设；工业因果未验证'],
                ['Adaptation / Runtime', '分层迁移；延迟标签、漂移、影子、因果回退', '合成或同设备受控；不是现场运行证据'],
                ['Independent Validator', '最后执行，冻结选择、失败保持、准入与审计', '研发最多 shadow_only；未授权生产部署'],
            ], [24, 43, 33], '表 3　职责与边界'),
            callout('端到端失败安全已演示', '实际后端 langgraph；正常路径 10 步，门控 shadow_only。注入特征工具失败后，独立验证器仍执行并返回 keep_baseline；后续角色被跳过。该演示不调用字面 LLM。', 'good'),
        ],
    },
    {
        'id': 'protocol', 'number': '03', 'title': '数据、隔离协议与实验覆盖', 'kicker': 'PROTOCOL / 三套证据不可混用',
        'blocks': [
            p('真实数据为 Mendeley 高炉单资产（EVRAZ ZSMK），目标为热金属 Si（%），预测提前 60 分钟；传感器延迟假设 0。0/120 分钟是标签发布时间的显式假设，不是现场发布时间；两种延迟先对齐共同目标，再按时间切分。ZJU 未训练、未合并。'),
            table(['协议', '训练/验证/评价', '隔离与用途'], [
                ['历史正式 70/15/15', '11,609 / 2,488 / 2,488；共同目标 16,585', '训练拟合、验证选择；最终测试只评冻结候选。未重跑'],
                ['嵌套 fold1', '5,804 / 1,741 / 1,742（训练/内层验证/未来 holdout）', '仅原始 70% 训练段；holdout 晚于各自训练/验证'],
                ['嵌套 fold2', '7,545 / 1,742 / 2,322（训练/内层验证/未来 holdout）', '扩展窗口；两个 holdout 不重叠；外层验证/测试不参与'],
                ['合成', '1,400 行，60/20/20；开发 42/43/44，holdout 101/102/103', 'E1/E4–E8 受控；已知真值仅评价，不传给诊断器'],
            ], [23, 39, 38], '表 4　数据与时间切分'),
            p('因果约束：标签仅在 target_time + release_lag ≤ forecast origin 时可用；新算子只读取起点及之前数据。滚窗最低非缺失覆盖 80%；滞后查找拒绝超过 2 小时的陈旧值。完整矩阵仅用时间元数据确定外层边界，再在特征构建前剔除外层标签。'),
            table(['实验', '已执行范围', '状态/边界'], [
                ['E1 可预测性', '8 类已知真值；真实训练/验证诊断', '已执行；不等于真实故障原因已证实'],
                ['E2 特征 / E3 模型', '固定、人工、项目内自动、Agent；矩阵另有外部 FLAML', '真实外层与嵌套；不声称 LLM 收益'],
                ['E4 工艺 / E5 动态', '合成已知方程与工况；真实工艺特征对照', '工艺机理与真实未见工况未验证'],
                ['E6 迁移 / E7 安全', '合成迁移与延迟门控；真实同设备受控缺失/错误更新', '不等于跨设备、跨工艺或现场安全'],
                ['E8 消融 / 架构', 'A0–A9；正常与失败状态图', '已执行；真实跨设备/跨工艺 blocked，现场 not_executed'],
            ], [22, 43, 35], '表 5　V2.0 实验覆盖'),
            note('原始外层验证 2,488 行与最终测试 2,488 行在完整矩阵中封存；历史正式测试与矩阵 holdout 不可合并、不可互相代替。'),
        ],
    },
    {
        'id': 'outer', 'number': '04', 'title': '真实高炉：历史冻结最终测试', 'kicker': 'REAL / OUTER FINAL TEST',
        'blocks': [
            p('历史正式运行实际后端为 langgraph，字面 LLM 调用 0。模型只用训练拟合、验证选择；最终测试仅评价冻结候选。研发门控与验证集最强固定基线比较，改善不足 0.5% 则保持该固定基线；固定 PLS 仅为历史参考。'),
            figure('outer', '图 2　冻结策略在独立最终测试上的 RMSE（每延迟 n=2,488）', '依据：test_metrics.csv、results.json；手工与项目内 AutoML 风格同值合并展示'),
            table(['延迟', '固定 PLS', '固定 RF', '手工 / 项目内 AutoML', 'Agent / R²', '门控'], [
                ['0 分钟', f(fixed(0,'fixed_pls')['rmse']), f(fixed(0,'fixed_rf')['rmse']), f(formal(0)['strategies']['manual']['test_rmse']['mean']), f(formal(0)['strategies']['agent']['test_rmse']['mean'])+' / '+f(formal(0)['strategies']['agent']['test_r2']['mean']), 'shadow_only'],
                ['120 分钟', f(fixed(120,'fixed_pls')['rmse']), f(fixed(120,'fixed_rf')['rmse']), f(formal(120)['strategies']['manual']['test_rmse']['mean']), f(formal(120)['strategies']['agent']['test_rmse']['mean'])+' / '+f(formal(120)['strategies']['agent']['test_r2']['mean']), 'keep_baseline'],
            ], [12, 15, 15, 23, 21, 14], '表 6　真实外层 RMSE 与门控（单位：Si 百分点）'),
            table(['延迟', 'E2 最佳特征 / 特征数', 'Agent 选择', '相对 PLS 的测试 Δ'], [
                ['0 分钟', '基础特征 / 59', 'model_agent_union_extra_trees（95 特征）', f(formal(0)['strategies']['agent']['test_delta_vs_fixed_pls'])],
                ['120 分钟', '传感器滞后 / 71', 'fixed_rf（59 特征）', '+'+f(formal(120)['strategies']['agent']['test_delta_vs_fixed_pls'])],
            ], [12, 30, 39, 19], '表 7　特征选择与策略冻结'),
            note('0 分钟：Agent 优于历史 PLS，但手工/项目内 AutoML 风格 0.1488 更优。120 分钟：Agent 选择 fixed_rf，劣于固定 PLS，与手工/项目内 AutoML 风格并列。固定 PLS R² 为 0.5941 / 0.5680。此处 AutoML 风格不是外部 AutoML。'),
        ],
    },
    {
        'id': 'nested', 'number': '05', 'title': '完整矩阵：真实嵌套 E2 / E3 / E8', 'kicker': 'REAL / NESTED HOLDOUT, OUTER SEALED',
        'blocks': [
            p('完整矩阵不访问原始外层验证/最终标签，只在原始训练段内做两个扩展窗口折。每折训练排序/预处理，内层验证选择，未来 holdout 只评价冻结候选。A7 为实际 FLAML 2.8.0；每次 8 秒，估计器 lgbm/rf/extra_tree，种子 42/43/44；不声称它独立完成特征发现。'),
            figure('nested', '图 3　真实嵌套 E8：A0、外部 FLAML、固定规则与固定 PLS', '依据：full_matrix/real_e8.csv；两个 holdout 不重叠，原始外层封存'),
            table(['延迟 / 折', 'A0 Agent', 'A7 FLAML', 'A8 固定规则', 'A9 固定 PLS', 'A0 门控'], [
                [f'{lag} / {fold}', f(nested(lag,fold)['strategies']['A0_full_agent']['holdout_rmse']['mean']), f(nested(lag,fold)['strategies']['A7_external_automl']['holdout_rmse']['mean']), f(nested(lag,fold)['strategies']['A8_fixed_rules']['holdout_rmse']['mean']), f(nested(lag,fold)['strategies']['A9_no_agent']['holdout_rmse']['mean']), nested(lag,fold)['gate']['decision']]
                for lag,fold in [(0,'fold1'),(0,'fold2'),(120,'fold1'),(120,'fold2')]
            ], [17, 15, 15, 17, 17, 19], '表 8　嵌套真实对照（RMSE，Si 百分点）'),
            callout('负结果保留', 'A0 在 0/4 折优于固定 PLS、1/4 优于 FLAML、2/4 优于固定规则；折1 研发门控 shadow_only，折2 keep_baseline。折2 A0 实际选择 fixed_persistence。该结果不构成工业增益证据。', 'warning'),
            note('真实候选拟合 112 次（每折 16 类），合计 227.98 秒；FLAML 记录 99 个配置（config_history 计数，不等于所有内部尝试）。特征 top20 两折 Jaccard 均为 0.6667（0/120 分钟）。'),
        ],
    },
    {
        'id': 'diagnosis', 'number': '06', 'title': 'E1 可预测性诊断：已知真值与干预', 'kicker': 'SYNTHETIC / KNOWN TRUTH + REAL DIAGNOSIS',
        'blocks': [
            p('E1 对 clean、lag_hidden、missing_sensor、sensor_noise、label_noise、time_misalignment、latent_unobserved、regime_change 八类场景做已知真值对照。固定规则只看质量/契约阈值；统计基线只看相关性/分块变化；混合 Agent 同时使用两类证据。真值只用于评价。'),
            figure('diagnosis', '图 4　E1 方法对照及三类有针对性干预的改善', '依据：full_matrix/synthetic_results.json；E1 方法各 24 样本，干预为三种子均值'),
            table(['已知场景', '干预前 RMSE', '干预后 RMSE', '针对性干预'], [
                [s, intervention(s,'baseline'), intervention(s,'intervention'), '3/3' if s in ['lag_hidden','missing_sensor','sensor_noise'] else '0/3（未提供恢复算子）']
                for s in ['clean','lag_hidden','missing_sensor','sensor_noise','label_noise','time_misalignment','latent_unobserved','regime_change']
            ], [29, 18, 18, 35], '表 9　E1 已知真值干预（均值；未干预场景前后相同）'),
            table(['方法', '主因准确率', '原因召回', '误报率', '样本'], [
                [label, f(MATRIX['synthetic']['E1']['summary'][k]['accuracy']), f(MATRIX['synthetic']['E1']['summary'][k]['cause_recall']), f(MATRIX['synthetic']['E1']['summary'][k]['false_positive_rate']), str(MATRIX['synthetic']['E1']['summary'][k]['n'])]
                for k,label in [('agent_hybrid','混合 Agent'),('fixed_rules','固定规则'),('statistical','统计诊断')]
            ], [27, 21, 21, 18, 13], '表 10　合成 E1 诊断对照'),
            note('真实训练/验证诊断：残差 lag1 自相关在 0/120 分钟分别为 −0.2059 / 0.2068；均出现 residual_temporal_structure，提出标签动态、传感器滞后、滚窗与工艺假设。不能据此断言工业低精度的唯一原因。'),
        ],
    },
    {
        'id': 'knowledge', 'number': '07', 'title': 'E4 工艺知识与 E5 可观测路由', 'kicker': 'SYNTHETIC / GRAYBOX & ROUTING',
        'blocks': [
            p('工艺知识以版本化算子及约束表达。真实压力平衡 dP − dPu − dPl 有 14,097 个有效行，中位绝对残差 0、超阈值率 0（阈值 0.05）；温度组、气体/氧气比率及 R 单位映射未验证工业因果。真实工艺特征组在固定 Ridge 下未优于基础特征。'),
            figure('knowledge', '图 5　E4 已知方程对照与 E5 可观测工况路由', '依据：full_matrix/synthetic_results.json；灰箱与固定多模型均为合成 oracle'),
            table(['E4 方法', 'RMSE', '约束违反率', '解释'], [
                ['原始当前变量', f(smean('E4','raw_current')), '—', '不含已知滞后'],
                ['数据滞后', f(smean('E4','data_lag')), '—', '线性模型可学习滞后关系'],
                ['工艺关系特征', f(smean('E4','process_feature')), '—', '已知 x1+x2 关系'],
                ['非负约束', f(smean('E4','constrained')), '0.0000', '非负滞后系数；截距不限'],
                ['灰箱 oracle', f(smean('E4','graybox_oracle')), '—', '已知工况方程；不是工业机理验证'],
            ], [25, 17, 18, 40], '表 11　E4 完整矩阵已知方程与工况对照'),
            table(['E5 路由方法', 'RMSE', '说明'], [
                ['全局模型', f(sum(x['metrics']['global']['rmse'] for x in MATRIX['synthetic']['E5']['routing'])/3), '单一模型'],
                ['固定多模型 oracle', f(sum(x['metrics']['fixed_multimodel_oracle']['rmse'] for x in MATRIX['synthetic']['E5']['routing'])/3), '已知工况；不是现场可用模型'],
                ['动态路由', f(sum(x['metrics']['dynamic_router']['rmse'] for x in MATRIX['synthetic']['E5']['routing'])/3), '可观测合成状态信号；非现场工况标签'],
            ], [29, 18, 53], '表 12　E5 路由对照'),
            note('正式 2.0 初始 E4 使用不同的已知方程场景：数据滞后/工艺/灰箱 RMSE 为 0.0782 / 0.0780 / 0.0778；完整矩阵 E4 另含工况系数变化，不能与上表混用。'),
        ],
    },
    {
        'id': 'events', 'number': '08', 'title': 'E5 多阶段、漂移与突变响应', 'kicker': 'SYNTHETIC / EVENTS & RECOVERY',
        'blocks': [
            p('E5 受控构造稳态、负荷变化、阶段切换、缓慢漂移、突发扰动与恢复。对照全局模型、S3 在线残差、漂移检测后重训及固定多模型 oracle。事件评价使用 F1、检测延迟与恢复时间；oracle 使用已知工况，不等于现场可部署。'),
            figure('events', '图 6　E5 各场景 RMSE 及事件 F1 / 检测延迟', '依据：full_matrix/synthetic_results.json；稳态无事件，F1 与检测延迟记为 —'),
            table(['场景', '全局', 'S3 在线', '漂移后重训', '固定 oracle', '事件 F1', '检测延迟（行）'], [
                [label, f(smean('E5','global',s)), f(smean('E5','S3_online_residual',s)), f(smean('E5','drift_retrain',s)), f(smean('E5','fixed_multimodel_oracle',s)), event(s,'f1'), event(s,'detection_delay_rows')]
                for s,label in [('steady','稳态'),('load_change','负荷变化'),('phase_switch','阶段切换'),('slow_drift','缓慢漂移'),('abrupt_disturbance','突发扰动'),('recovery','恢复')]
            ], [18, 13, 13, 15, 14, 13, 14], '表 13　E5 事件与模型对照（RMSE 均值）'),
            callout('恢复与负结果', '阶段切换 F1 0.5670，检测延迟 79.3333 行；慢漂移检测延迟 77.3333 行。突发扰动恢复时间 20 行，恢复场景 86.3333 行。漂移后重训在突发扰动/恢复中不一定优于 S3 或静态。', 'warning'),
            note('此处事件与恢复指标只适用于合成工况与本实验定义；真实现场工况标签、长期运行及审批未执行。'),
        ],
    },
    {
        'id': 'transfer', 'number': '09', 'title': 'E6 能力资产与迁移策略', 'kicker': 'CAPABILITY / SYNTHETIC + SAME-DEVICE CONTROLLED',
        'blocks': [
            p('统一能力资产为 Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence。迁移顺序：直接迁移 → 输入适配 → 特征重构 → 模型适配 → 模型重建 → 拒绝/回退。真实跨设备授权缺失时拒绝；不能将同设备受控缺失解释为跨设备验证。'),
            figure('transfer', '图 7　E6 目标偏移、协变量偏移与工况变化下的策略对照', '依据：full_matrix/synthetic_results.json；预算为目标标签数，T2 需要目标标签'),
            table(['合成场景 / 预算', 'T1 直传', 'T2 微调', 'T3 对齐', 'T4 CORAL', 'T0 重训', '能力规划'], [
                [label+' / '+str(b), transfer(s,b,'T1_direct'), transfer(s,b,'T2_fine_tune'), transfer(s,b,'T3_feature_alignment'), transfer(s,b,'T4_CORAL'), transfer(s,b,'T0_from_scratch'), transfer(s,b,'capability_planner')]
                for s,label,b in [('target_shift','目标偏移',0),('target_shift','目标偏移',20),('target_shift','目标偏移',100),('covariate_shift','协变量',20),('regime_change','工况变化',20),('regime_change','工况变化',100)]
            ], [22, 13, 13, 13, 13, 13, 13], '表 14　E6 合成策略对照（RMSE；预算 0/20/100/200 中选列）'),
            table(['真实同设备受控', 'T1/中位数', 'M2 KNN', '能力规划', '重构前', '重构后'], [
                [f'{lag} / {fold}', real_e6(lag,fold,'T1_direct_median'), real_e6(lag,fold,'M2_KNN'), real_e6(lag,fold,'capability_planner'), real_e6(lag,fold,'feature_reconstruction_baseline'), real_e6(lag,fold,'feature_reconstruction')]
                for lag,fold in [(0,'fold1'),(0,'fold2'),(120,'fold1'),(120,'fold2')]
            ], [22, 16, 16, 16, 15, 15], '表 15　真实人工资产受控缺失/重构（RMSE）'),
            note('策略选择事后评价：14/36 与可用策略的 holdout 最优 ID 一致，平均 regret RMSE 0.0809；事后评价不参与选择。能力规划负迁移 0/36（实验定义）。真实人工资产可因果重构 diff6h__Th；A0 资产另测 pressure_balance_residual，折2 回退至 fixed_persistence 时无对应可重构特征。'),
        ],
    },
    {
        'id': 'safety', 'number': '10', 'title': 'E7 长期运行与安全演进', 'kicker': 'RUNTIME / CAUSAL ROLLBACK, NONZERO EXPOSURE',
        'blocks': [
            p('E7 对照静态、S3 在线残差、无门控错误更新、影子与完整门控。合成标签延迟 0/3/6 行；零延迟实际为最小可用延迟 1 行 max(delay,1)，不假装同一行发布。真实部分为同设备嵌套 holdout 注入受控错误更新，不是现场故障。'),
            figure('safety', '图 8　E7 合成门控回退：精度与错误输出暴露并列', '依据：full_matrix/synthetic_results.json；错误输出占比为实际输出，不等于首次错误提案是否上线'),
            table(['合成标签延迟（行）', '静态', 'S3 在线', '无门控错误', '门控', '回退成功', '错误输出占比'], [
                [str(d), runtime(d,'static'), runtime(d,'S3_online_residual'), runtime(d,'ungated_wrong_update'), runtime(d,'gated'), '3/3', f(sum(x['gate']['wrong_live_fraction'] for x in MATRIX['synthetic']['E7']['rows'] if x['label_delay_rows']==d)/3)]
                for d in [0,3,6]
            ], [21, 13, 13, 15, 13, 12, 13], '表 16　合成 E7（RMSE；错误输出占比为门控实际暴露）'),
            table(['真实延迟 / 折', '静态', 'S3 在线', '无门控错误', '门控', '回退', '错误输出占比'], [
                [f'{lag} / {fold}', real_runtime(lag,fold,'static'), real_runtime(lag,fold,'S3_online_residual'), real_runtime(lag,fold,'ungated_wrong_update'), real_runtime(lag,fold,'gated'), '是' if real_gate(lag,fold)['rollback_success'] else '否', f(real_gate(lag,fold)['wrong_live_fraction'])]
                for lag,fold in [(0,'fold1'),(0,'fold2'),(120,'fold1'),(120,'fold2')]
            ], [21, 13, 13, 15, 13, 12, 13], '表 17　真实同设备受控错误更新（RMSE）'),
            note('真实 4/4 回退，但错误输出占比仍为 0.0006 / 0.0004 / 0.0011 / 0.0009。首次错误提案上线率为 1/1（受控实验），不等于实际错误输出占比。合成名义 95% 区间的门控覆盖约 0.6650；真实门控覆盖 0.8410 / 0.9862 / 0.8146 / 0.9927。S3 更准不等于门控无价值；门控主要贡献是受控回退。'),
        ],
    },
    {
        'id': 'ablation', 'number': '11', 'title': 'E8 消融、研发成本与验收判断', 'kicker': 'ABLATION / NO LLM ATTRIBUTION',
        'blocks': [
            p('E8 逐项关闭诊断、特征发现、模型搜索、工艺知识、独立验证与迁移规划，并与固定规则、外部 FLAML、无 Agent 对照。真实 A6 使用同一 A0 E3 资产，无/有规划在本实验同值；真实 A5 取消改善门槛但不授权部署，不能等同于合成沙箱绕过验证器。'),
            table(['合成变体', 'RMSE', '解释'], [
                ['A0 完整 Agent', ablation('A0_full_agent'), '受控已知真值'],
                ['A1 无诊断 / A2 无特征发现', ablation('A1_no_diagnosis'), '均回到当前变量，无已知滞后'],
                ['A3 无模型搜索', ablation('A3_no_model_search'), '保留特征后与 A0 并列'],
                ['A4 无 / 有工艺知识', ablation('A4_no_process_knowledge')+' / '+ablation('A4_full_process_knowledge'), '独立已知方程场景；并非每个种子都改善'],
                ['A5 无验证器（沙箱）', '—', '完整门控拒绝；绕过产生不安全动作（1/1）'],
                ['A6 无 / 有迁移规划', ablation('A6_no_transfer_planning')+' / '+ablation('A6_full_transfer_planning'), '受控目标偏移；策略选择质量另见 E6'],
                ['A7 外部 FLAML', ablation('A7_external_automl'), '4 秒/种子；不是 AutoML 性能上界'],
                ['A8 固定规则', ablation('A8_fixed_rules'), '与 A0 并列，不能归因于 Agent 或 LLM'],
                ['A9 无 Agent', ablation('A9_no_agent'), '合成当前变量基线'],
            ], [31, 21, 48], '表 18　合成 E8 消融（RMSE 均值）'),
            table(['真实 E8 消融', '0 / fold1', '0 / fold2', '120 / fold1', '120 / fold2'], [
                [label, f(nested_rmse(0,'fold1',k)), f(nested_rmse(0,'fold2',k)), f(nested_rmse(120,'fold1',k)), f(nested_rmse(120,'fold2',k))]
                for k,label in [('A1_no_diagnosis','A1 无诊断'),('A2_no_feature_discovery','A2 无特征发现'),('A3_no_model_search','A3 无模型搜索'),('A4_no_process_knowledge','A4 无工艺知识'),('A5_no_validator','A5 取消门槛'),('A6_no_transfer_planning','A6 无迁移规划（同资产）')]
            ], [30, 17, 17, 18, 18], '表 19　真实嵌套 E8 消融（RMSE）'),
            p('研发成本：历史正式每种延迟 14 个计划/执行搜索试验、26 次拟合，耗时 41.30 / 40.41 秒；完整矩阵 112 次候选拟合、227.98 秒，运行总耗时 367.41 秒。候选拟合耗时、FLAML 配置数、端到端耗时口径不同，不能直接比较“等性能更低成本”。'),
            callout('初始模型研发验收未达成', '未证明 Agent 在独立时间测试上稳定优于固定基线、人工或外部 AutoML，也未证明等性能更低成本。0 分钟相对历史 PLS 的局部改善不改变此判断。', 'warning'),
        ],
    },
    {
        'id': 'conclusion', 'number': '12', 'title': '综合结论、限制与下一步', 'kicker': 'CONCLUSION / 研发版，不是部署结论',
        'blocks': [
            table(['维度', '已实现/已验证', '结论与限制'], [
                ['体系与工程', '九角色、能力工具、资产、轨迹、失败保持', '状态图可运行；未调用字面 LLM，不能归因于 LLM'],
                ['诊断与研发', 'E1 已知真值准确率/召回 1.0000；特征与模型流水线', '真实故障原因未验证；初始研发收益验收未达成'],
                ['迁移与适配', '分层策略、同设备受控缺失/重构、合成预算对照', '真实跨设备/跨工艺 blocked；不能用同设备替代'],
                ['动态与安全', 'E5 合成事件、E7 门控与因果回退', '门控可回退，但暴露非零；真实现场未执行'],
                ['可复现与治理', '冻结测试、哈希、候选、轨迹、独立审计', '研发最多 shadow_only；无生产审批'],
            ], [20, 41, 39], '表 20　成果与证据边界汇总'),
            callout('三个必须区分的结论', '1）系统能力已实现，不等于预测精度优势。2）合成已知真值与受控实验，不等于真实工业因果或现场安全。3）外层冻结测试与嵌套 holdout 是不同证据，不可混合或据测试反向重选。', 'info'),
            bullets([
                '优先补独立时间段与外部资产：明确资产/工艺语义、单位、共享变量映射、时间戳及标签发布时间；记录授权。',
                '补真实故障与专家标签：将真实低精度原因与合成已知真值区分；验证诊断、工艺关系与干预是否有效。',
                '补统一研发成本：在相同特征空间、时间预算与资源条件下对照人工、外部 AutoML、固定规则和 Agent，并保留失败。',
                '补现场准入与长期运行：真实工况标签、人工审批、生产资源、监控、回退与长期追踪；当前不授权部署。',
                '2.1 反馈闭环及独立种子复核另行归档；不作为本报告 V2.0 主结论。',
            ]),
            note('原始方案验收：初始模型研发未达成；诊断在已知真值上得到局部支持；迁移/动态/安全只在合成或同设备受控范围内得到部分证据。真实跨设备、跨工艺与现场运行未验证。'),
        ],
    },
    {
        'id': 'sources', 'number': '13', 'title': '复现、产物与来源索引', 'kicker': 'REPRODUCIBILITY / READ-ONLY REPORT BUILD',
        'blocks': [
            p('本报告仅读取历史成果并重绘图表；未运行旧最终测试、未覆盖历史报告。下列命令为历史复现入口；如需复跑，请使用独立输出目录，避免覆盖正式结果。'),
            code('pip install -e \'.[automl,orchestration,visualization]\'\npython run.py discovery --suite all --backend auto\npython run.py discovery-matrix --suite all --backend auto\npython -m pytest -q -o addopts=\'\''),
            table(['来源/产物', '用途', '位置（相对本报告目录）'], [
                ['原始升级方案', '目标、方法与验收标准', '../../../../uploads/Agentic_Soft_Sensing_2.0_升级计划方案.md'],
                ['历史正式报告与结果', '外层冻结测试、合成扩展、审计', '../UPGRADE_2_0_REPORT.md；../results.json；../validation_audit.json'],
                ['完整矩阵报告与结果', '嵌套对照、合成 E1–E8、架构、覆盖', '../full_matrix/FULL_MATRIX_REPORT.md；../full_matrix/matrix_results.json'],
                ['指标与可追溯产物', '外层/嵌套指标、候选、轨迹、资产', '../test_metrics.csv；../full_matrix/real_e8.csv；../full_matrix/real_e6.csv；../full_matrix/real_e7.csv'],
                ['方法与状态', '协议、模块、历史边界', '../../../docs/AGENTIC_2_0.md；../full_matrix/coverage.json'],
            ], [24, 34, 42], '表 21　来源索引'),
            table(['历史运行/审计', '标识或结果'], [
                ['正式运行（UTC）', '2026-12-15T10:22:11.608761+00:00'],
                ['合成扩展（UTC）', '2026-12-15T10:36:12.183178+00:00；未重跑真实最终测试'],
                ['完整矩阵（UTC）', '2026-12-16T03:07:47.115254+00:00；367.408 秒'],
                ['方案 SHA-256', 'be9c3cd1880522179fb491cee8079e123f8b9c33ed3d7f13a4f6533cba7942f1'],
                ['正式审计', '冻结候选对 12；候选行 60；测试行 16；PLS 复现差 8.33e−17；模型工件哈希有效'],
                ['完整矩阵测试', '154 passed（历史记录）；本报告不重跑实验或测试'],
            ], [28, 72], '表 22　历史标识与审计'),
            note('报告生成器：本目录 build_report.py；输出为 Markdown、离线 HTML、PDF、Word 及图表。图表采用本报告重绘；历史图、报告与模型工件保留原位。'),
        ],
    },
]

# Labels that appear only in the charts (included in the embedded font subset).
CHART_TEXT = '''V2.0 角色分工与独立治理\n任务 / 数据 诊断 / 假设 特征 / 模型 能力资产 环境适配 运行监控 独立验证\n规划器只提议白名单与预算；确定性工具执行；验证器不能关闭\n数据契约 / 质量 预测信息 / 残差 时滞 / 动态 / 工艺 特征 + 模型 + 证据 直传 → 重构 → 拒绝 延迟 / 漂移 / 回退 最后执行 / 保持基线\n能力资产：Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence\n真实外层冻结最终测试 RMSE（Si 百分点）\n0 分钟 120 分钟 固定 PLS 固定 RF 手工 / 项目内 AutoML Agent\n真实嵌套 E8：四种策略 RMSE（Si 百分点）\n折1 折2 外部 FLAML 固定规则 固定 PLS\nE1 诊断对照 E1 针对性干预 混合 Agent 统计诊断 主因准确率 原因召回 误报率\n干预前 干预后 隐藏滞后 缺失传感器 传感器噪声\nE4 已知方程（RMSE） E5 可观测工况路由（RMSE） 原始当前 数据滞后 工艺特征 非负约束 灰箱 oracle 全局 固定多模型 动态路由\nE5 各场景 RMSE E5 事件 F1 与检测延迟 稳态 负荷变化 阶段切换 缓慢漂移 突发扰动 恢复 S3 在线 漂移后重训 固定 oracle 事件 F1 检测延迟（行）\nE6 目标偏移 E6 协变量偏移 E6 工况变化 目标标签预算 T1 直传 T2 微调 T0 重训 能力规划\nE7 合成：模型 RMSE E7 合成：门控错误输出占比 标签延迟（行） 静态 无门控错误 门控 错误输出占比 各延迟 3/3 回退 0.0017 0.0050 0.0100\n历史最终测试 / 外层 嵌套 holdout / 真实 合成 / 受控 研发版 不授权部署\nRMSE R² Si 百分点'''
