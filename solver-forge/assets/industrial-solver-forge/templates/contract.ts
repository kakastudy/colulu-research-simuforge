/**
 * contract.ts —— 领域契约（唯一领域入口）
 *
 * 本文件是本项目唯一允许写领域知识的文件。
 *
 * 纪律（`references/09-ui-and-layout.md` §2）：
 *   1. 骨架代码（布局、模块、服务、引擎接线）里不许出现设备名、化学式、工艺阈值；
 *      `grep` 骨架目录命中领域词 = 越界，不需要争论。
 *   2. 换领域只改这一个文件 + `domain.json` 的阈值表；若需要改骨架才能接入，先改的是
 *      契约的表达力，不是骨架。
 *   3. 这里的每个名字都要能被三层同名探针检查：契约 `metricKey` === 求解器 metrics 键
 *      === `domain.json` 的 `variables[].name`。拼错不会报错，会让门禁静默通过。
 *   4. 阈值旁边必须带 baseline 文案（"限值 570，常态带 560–568"）；裸限值不可判读。
 *   5. 三态必须解耦：同一字段只属于一个态。运行量异常 → 反查能力量 → 定位物质量，
 *      这条因果链靠结构承载，不靠文案。
 *
 * 类型即骨架：三态、KPI、指标、场景、节点表。领域实例全部写成 PLACEHOLDER，
 * 复制本文件后逐项替换；不要为了"看起来能跑"填一个像真的但没依据的数。
 */

// ── 品牌常量：全站唯一落点（references/16-naming-and-branding.md）──────────────
//
// 每个仿真/决策系统都是一个 SimDex 系统：
//     SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>
//
// 页面 title、页头、关于页、审计 ref、工作台记录 id 全部从这里派生。
// 组织规范若要求字面 "+"，只改 separator 一处；任何页面都不要再写一遍字符串。

export const BRAND = {
  short: 'SimDex',
  full: 'Simulation & Intelligent Model-based Decision EXecution',
  separator: '·',
} as const;

/** 系统正式名（≤20 个汉字，不带版本号；版本进 about/manifest）。 */
export const SYSTEM_NAME = '<系统名称>';

/** 归口标识：进 URL、service id、审计 ref、工作台记录 id。 */
export const SYSTEM_SLUG = 'simdex-<domain>';

/** 全称：关于页、报告封面、交接包首句。 */
export const SYSTEM_TITLE = `${BRAND.short}：${BRAND.full} ${BRAND.separator} ${SYSTEM_NAME}`;

/** 短名：页面 title、页签、卡片、会话标题。 */
export const SYSTEM_SHORT_TITLE = `${BRAND.short} ${BRAND.separator} ${SYSTEM_NAME}`;

/** 唯一合法 logo 素材（181×141，6,186 B，sha256 56b51037…）。 */
export const LOGO_FILE = 'simdex-logo.jpg';

/** 数据可信度标签：同一个结论不得混用两种（`SKILL.md` §9）。 */
export type Confidence = 'FACT' | 'INFER' | 'PRIOR' | 'GRAY';

/** 展示/告警的封闭四态：缺"未知"就会出现"抓不到就绪信号却显示正常"。 */
export type StatusLevel = 'normal' | 'warn' | 'critical' | 'unknown';

/** 指标方向：决定"变好"是哪一边，方向写反，迭代会朝反方向优化。 */
export type Direction = 'up' | 'down' | 'band';

/** 数值来源：模型值、实测值、软测量必须分字段，不许共用一个键。 */
export type ValueSource = 'model' | 'meas' | 'soft-sensor';

/** 动作分级：参考实现里不存在 auto 级；要加必须先有回滚与限幅证据。 */
export type DecisionMode = 'advisory' | 'confirm' | 'shield';

/** 信息层级：L1 骨架永不折叠，L2 异常升维，L3 详情进抽屉。 */
export type InfoLevel = 'L1' | 'L2' | 'L3';

/** 模块六类角色：任何一个模块都能被归入且只归入一类。 */
export type ModuleRole = 'input' | 'process' | 'output' | 'observe' | 'decide' | 'config';

// --------------------------------------------------------------------------- //
// 三态：物质量 / 能力量 / 运行量
// --------------------------------------------------------------------------- //

/**
 * material / 物质量：进出的、可称重的。挂在"边"上，不挂在节点主指标上。
 * 累积量与瞬时量不同表不同单位——否则趋势图会出现"永远上涨的直线"。
 */
export interface MaterialState {
  readonly id: string;
  readonly label: string;
  readonly unit: string;
  /** 帧里的键名（metrics.* 或 meas.*），不是显示名。 */
  readonly valueKey: string;
  readonly source: ValueSource;
  /** true = 累积量（进 material），false = 瞬时量。 */
  readonly cumulative: boolean;
  readonly confidence: Confidence;
}

/**
 * performance / 能力量：设备"能不能干好"。异常方向性的中间层。
 * 它既不当因也不当果——所以不与 operational 共用字段。
 */
export interface PerformanceState {
  readonly id: string;
  readonly label: string;
  readonly unit: string;
  readonly valueKey: string;
  readonly source: ValueSource;
  /** baseline 文案：常态带与限值必须同时给，例如 "常态 0.92–0.95，低于 0.88 判异常"。 */
  readonly baseline: string;
  readonly warn: number;
  readonly critical: number;
  readonly direction: Direction;
  readonly confidence: Confidence;
}

/**
 * operational / 运行量：当下实际跑在哪。节点主指标从这里取。
 * 设定值不放进本态（否则"偏差"永远为 0），设定值单列 inputs。
 */
export interface OperationalState {
  readonly id: string;
  readonly label: string;
  readonly unit: string;
  readonly valueKey: string;
  readonly setpointKey?: string;
  readonly source: ValueSource;
  readonly baseline: string;
  readonly warn: number;
  readonly critical: number;
  readonly direction: Direction;
  readonly confidence: Confidence;
}

// --------------------------------------------------------------------------- //
// 指标 / KPI / 场景
// --------------------------------------------------------------------------- //

/** 指标：warn / critical 两级 + 方向 + 基线文案，四者缺一即视为没给信息。 */
export interface MetricSpec {
  readonly key: string;
  readonly label: string;
  readonly unit: string;
  readonly warn: number;
  readonly critical: number;
  readonly direction: Direction;
  /** 小数位：等宽显示 + tabular-nums，否则实时刷新时字宽抖动。 */
  readonly decimals: number;
  /** baseline 文案，例如 "限值 570，常态带 560–568"。裸限值不合格。 */
  readonly baseline: string;
  readonly source: ValueSource;
  readonly state: 'material' | 'performance' | 'operational';
}

/** KPI 卡：一个数 + 单位 + baseline 文案 + 它指向的动作。缺动作就别上屏。 */
export interface KpiSpec {
  readonly id: string;
  readonly label: string;
  readonly unit: string;
  /** 必须是 METRICS 里存在的 key（三层同名的第二跳）。 */
  readonly metricKey: string;
  /** baseline 文案是必填的：只给现值不给参照，读数无法判读。 */
  readonly baseline: string;
  readonly betterWhen: 'higher' | 'lower';
  readonly target?: number;
  /** 这个数异常时值班员该做什么（一个动作，不是一段说明）。 */
  readonly action: string;
  readonly decimals: number;
}

/**
 * 场景：≥3 个，落点互异。`expectedHotspot` 就是"期望告警落在哪些节点"——
 * 任意两个场景的落点不得完全相同，否则等于只测了一个工况（`references/04` §6）。
 */
export interface ScenarioSpec {
  readonly id: string;
  readonly label: string;
  readonly description: string;
  /** 期望告警落点（节点/通道 id 列表）。两场景相同 = 没有泛化证据。 */
  readonly expectedHotspot: readonly string[];
  /** 这个场景证明什么（一句话）。 */
  readonly witness: string;
  /** 场景对输入的扰动：键是 inputs 名，值是倍率或偏移，写法必须固定。 */
  readonly inputs?: Readonly<Record<string, number>>;
  readonly seed?: number;
}

/** 节点（工段）：主指标 1 个，次指标 ≤2 个；坐标由拓扑派生，不许写像素。 */
export interface StageMeta {
  readonly id: string;
  readonly label: string;
  readonly kind: string;
  readonly role: ModuleRole;
  /** 主指标：必须能指向一个动作。 */
  readonly mainMetricKey: string;
  /** 次指标：只在异常升维（L2）时展开，≤2 个，否则槽位通胀、权重全平。 */
  readonly secondaryMetricKeys: readonly string[];
  /** 布局栅格坐标（不是像素）：0..n 的列/行，实际像素由布局协调层算。 */
  readonly position: { readonly x: number; readonly y: number };
  /** 该节点的出处标记：版本 + 质量（实测/软测量/模型）。 */
  readonly evidence: string;
}

// --------------------------------------------------------------------------- //
// 领域实例（PLACEHOLDER —— 逐项替换成你的物理量）
// --------------------------------------------------------------------------- //

export const CONTRACT_VERSION = '0.1.0';

/** 场景集：至少 3 个，落点互不相同。 */
export const SCENARIOS: readonly ScenarioSpec[] = [
  {
    id: 'nominal',
    label: '<设计工况>',
    description: '<标称负荷、标称参数，用来建立基线>',
    expectedHotspot: [],
    witness: '<基线正常：不该出现任何告警>',
  },
  {
    id: 'low-load',
    label: '<低负荷工况>',
    description: '<负荷降到约 50%，看低负荷是否还成立>',
    expectedHotspot: ['node-1'],
    witness: '<低负荷泛化：主指标偏低但不越限>',
  },
  {
    id: 'param-shift',
    label: '<参数扰动工况>',
    description: '<关键参数（热值/活性/内阻）按 ±10% 扰动>',
    expectedHotspot: ['node-2'],
    witness: '<参数扰动鲁棒：能力量下降、运行量跟随>',
  },
];

/** 指标表：key 必须与求解器 metrics 键逐字一致。 */
export const METRICS: readonly MetricSpec[] = [
  {
    key: '<metric_main>',
    label: '<主运行量>',
    unit: '<unit>',
    warn: 0,
    critical: 0,
    direction: 'band',
    decimals: 1,
    baseline: '<常态带 a–b，限值 c>',
    source: 'model',
    state: 'operational',
  },
  {
    key: '<metric_performance>',
    label: '<能力量>',
    unit: '1',
    warn: 0,
    critical: 0,
    direction: 'down',
    decimals: 3,
    baseline: '<常态 0.9x–0.9y，低于 0.9z 判异常>',
    source: 'model',
    state: 'performance',
  },
  {
    key: '<metric_material>',
    label: '<物质量·瞬时>',
    unit: '<unit>',
    warn: 0,
    critical: 0,
    direction: 'band',
    decimals: 2,
    baseline: '<设计值 d，允许 ±e%>',
    source: 'meas',
    state: 'material',
  },
];

/** KPI 区：3–6 个，每个都能指向一个动作。 */
export const KPIS: readonly KpiSpec[] = [
  {
    id: 'kpi-main',
    label: '<主 KPI>',
    unit: '<unit>',
    metricKey: '<metric_main>',
    baseline: '<常态带 a–b>',
    betterWhen: 'higher',
    decimals: 1,
    action: '<越限时先看哪个节点 / 做哪个动作>',
  },
  {
    id: 'kpi-residual',
    label: '<守恒残差>',
    unit: '1',
    metricKey: '<residual_metric>',
    baseline: '<阈值 t；超过即一票否决>',
    betterWhen: 'lower',
    decimals: 4,
    action: '<残差超限时先停迭代，查离散与记账，不要调阈值>',
  },
];

/**
 * 节点表（STAGE_META）：拓扑节点 id 必须与求解器 init 回执的 nodes[] 集合相等。
 * 领域契约可以有更多节点（操作视角），但求解器上报的节点必须都能在这里找到。
 */
export const STAGE_META: Readonly<Record<string, StageMeta>> = {
  'node-1': {
    id: 'node-1',
    label: '<节点 1 显示名>',
    kind: '<feed|reactor|tank|machine|separator>',
    role: 'process',
    mainMetricKey: '<metric_main>',
    secondaryMetricKeys: ['<metric_performance>'],
    position: { x: 0, y: 0 },
    evidence: '<solver:name@version / 质量标记>',
  },
  'node-2': {
    id: 'node-2',
    label: '<节点 2 显示名>',
    kind: '<kind>',
    role: 'output',
    mainMetricKey: '<metric_main>',
    secondaryMetricKeys: [],
    position: { x: 1, y: 0 },
    evidence: '<solver:name@version / 质量标记>',
  },
};

/** 三态清单（给 UI 与探针用的一处真源，避免两处各写一份）。 */
export const MATERIAL_STATES: readonly MaterialState[] = [
  {
    id: 'mat-1',
    label: '<物质量 1>',
    unit: '<unit>',
    valueKey: '<metric_material>',
    source: 'meas',
    cumulative: false,
    confidence: 'FACT',
  },
];

export const PERFORMANCE_STATES: readonly PerformanceState[] = [
  {
    id: 'perf-1',
    label: '<能力量 1>',
    unit: '1',
    valueKey: '<metric_performance>',
    source: 'model',
    baseline: '<常态带 a–b>',
    warn: 0,
    critical: 0,
    direction: 'down',
    confidence: 'INFER',
  },
];

export const OPERATIONAL_STATES: readonly OperationalState[] = [
  {
    id: 'op-1',
    label: '<运行量 1>',
    unit: '<unit>',
    valueKey: '<metric_main>',
    setpointKey: '<input_setpoint>',
    source: 'model',
    baseline: '<常态带 a–b>',
    warn: 0,
    critical: 0,
    direction: 'band',
    confidence: 'INFER',
  },
];

/** 决策分级：shield 优先级最高，不得被规则顺序意外压后；auto 级故意不存在。 */
export const DECISION_LEVELS: readonly DecisionMode[] = ['shield', 'confirm', 'advisory'];

/** 帧结构契约：缺字段要显式降级，不许用 0 填平。 */
export const FRAME_FIELDS = [
  't',
  'index',
  'cursor',
  'inputs',
  'meas',
  'metrics',
  'decisions',
  'predictions',
  'meta',
] as const;

/**
 * 验收探针属性：探针是契约的一部分（`references/09` §9）。
 * 改结构必须同步验收脚本；没有探针的模块视为"未交付"，因为它无法被验收。
 */
export const PROBES = {
  layoutRegion: 'data-region',
  capsule: 'data-capsule',
  alertChip: 'data-alert-chip',
  scenarioButton: 'data-scenario',
  kpiCard: 'data-kpi',
  stageNode: 'data-stage',
} as const;
