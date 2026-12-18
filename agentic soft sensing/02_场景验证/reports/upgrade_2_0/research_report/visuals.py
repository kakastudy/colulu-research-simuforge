"""Programmatic Chinese figures for the V2.0 research report (no experiments)."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager
from matplotlib.colors import LogNorm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde

from content import MATRIX, FORMAL, f, formal, fixed, nested, smean, event, transfer, runtime
from prediction_data import LABELS, MODELS, ZOOM_END, ZOOM_START, frame, metrics, monthly_rmse, rolling_rmse

NAVY = '#10243A'
TEAL = '#00897B'
BLUE = '#2563EB'
ORANGE = '#EA580C'
PURPLE = '#7C3AED'
SLATE = '#64748B'
CORAL = '#DC2626'
LIGHT = '#E2E8F0'
BG = '#F8FAFC'


def setup(fonts: tuple[Path, Path]):
    for path in fonts:
        font_manager.fontManager.addfont(str(path))
    plt.rcParams.update({
        'font.family': 'Report CJK', 'font.size': 11, 'axes.labelcolor': NAVY,
        'text.color': NAVY, 'xtick.color': NAVY, 'ytick.color': NAVY,
        'axes.spines.top': False, 'axes.spines.right': False,
        'axes.edgecolor': '#CBD5E1', 'axes.labelsize': 11,
        'xtick.labelsize': 10, 'ytick.labelsize': 10, 'axes.titlesize': 13,
        'axes.titleweight': 'bold', 'figure.facecolor': 'white', 'axes.facecolor': 'white',
        'grid.color': '#E2E8F0', 'grid.linewidth': 0.7, 'svg.fonttype': 'path',
        'axes.unicode_minus': False, 'savefig.facecolor': 'white',
    })


def save(fig, key, out):
    fig.savefig(out / f'{key}.png', dpi=300, bbox_inches='tight', pad_inches=0.12)
    fig.savefig(out / f'{key}.svg', bbox_inches='tight', pad_inches=0.12)
    plt.close(fig)


def grid(ax, axis='y'):
    ax.set_axisbelow(True)
    ax.grid(axis=axis, alpha=0.85)


def bars(ax, values, labels, colors, width=0.62, decimals=4, limit=None):
    x = np.arange(len(values))
    b = ax.bar(x, values, color=colors, width=width, zorder=3)
    ax.set_xticks(x, labels)
    if limit is not None:
        ax.set_ylim(0, limit)
    for rect, value in zip(b, values):
        ax.text(rect.get_x()+rect.get_width()/2, rect.get_height()+max(values)*0.025, f'{value:.{decimals}f}', ha='center', va='bottom', fontsize=10, color=NAVY, weight='bold')
    grid(ax)
    return b


def legend(ax, loc='upper right', ncol=1):
    ax.legend(loc=loc, frameon=False, ncol=ncol, fontsize=9)


def architecture(out):
    fig, ax = plt.subplots(figsize=(10.8, 4.0))
    ax.set_xlim(0, 13.4); ax.set_ylim(0, 5.6); ax.axis('off')
    ax.text(0.25, 5.22, 'V2.0 角色分工与独立治理', fontsize=18, weight='bold', color=NAVY)
    top = [
        (0.35,'Orchestrator','规划器 / 预算', '#E0F2FE', BLUE),
        (2.95,'Data Intelligence','数据契约 / 质量', '#EDE9FE', PURPLE),
        (5.55,'Predictability','预测信息 / 残差', '#DCFCE7', TEAL),
        (8.15,'Feature Discovery','时滞 / 动态 / 工艺', '#FFEDD5', ORANGE),
        (10.75,'Model Architect','特征 / 模型', '#FEF3C7', '#D97706'),
    ]
    bottom = [
        (0.35,'Process Knowledge','工艺语义 / 约束', '#F1F5F9', SLATE),
        (2.95,'Capability Asset','特征 + 模型 + 证据', '#E0F2FE', BLUE),
        (5.55,'Adaptation','直传 → 重构 → 拒绝', '#F1F5F9', SLATE),
        (8.15,'Runtime','延迟 / 漂移 / 回退', '#F1F5F9', SLATE),
        (10.75,'Independent Validator','最后执行 / 保持基线', '#FEE2E2', CORAL),
    ]
    def box(x, y, title, sub, fill, edge):
        ax.add_patch(FancyBboxPatch((x,y), 2.25, 1.05, boxstyle='round,pad=0.04,rounding_size=0.12', facecolor=fill, edgecolor=edge, linewidth=1.2))
        ax.text(x+0.14,y+0.70,title,fontsize=11.2,weight='bold',color=NAVY)
        ax.text(x+0.14,y+0.28,sub,fontsize=9.3,color=SLATE)
    for x,t,s,c,e in top: box(x,3.65,t,s,c,e)
    for x,t,s,c,e in bottom: box(x,1.25,t,s,c,e)
    def arrow(points, color=SLATE, dashed=False):
        for a,b in zip(points,points[1:]):
            ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=11,linewidth=1.2,color=color,linestyle=(0,(3,2)) if dashed else '-',shrinkA=2,shrinkB=3))
    for x in [0.35,2.95,5.55,8.15]: arrow([(x+2.29,4.18),(x+2.56,4.18)])
    arrow([(11.88,3.61),(11.88,2.93),(4.08,2.93),(4.08,2.34)])
    for x in [0.35,2.95,5.55,8.15]: arrow([(x+2.29,1.78),(x+2.56,1.78)], dashed=x==0.35)
    ax.text(0.35,0.60,'规划器只提议白名单与预算；确定性工具执行；验证器不能关闭。',fontsize=10,color=NAVY)
    ax.text(0.35,0.23,'能力资产：Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence',fontsize=8.5,color=SLATE)
    save(fig,'architecture',out)


def outer(out):
    fig,ax=plt.subplots(figsize=(9.0,3.65))
    x=np.arange(2); width=.18
    series=[('固定 PLS',[fixed(l,'fixed_pls')['rmse'] for l in [0,120]],SLATE),('固定 RF',[fixed(l,'fixed_rf')['rmse'] for l in [0,120]],PURPLE),('手工 / 项目内 AutoML',[formal(l)['strategies']['manual']['test_rmse']['mean'] for l in [0,120]],ORANGE),('Agent',[formal(l)['strategies']['agent']['test_rmse']['mean'] for l in [0,120]],TEAL)]
    for i,(label,values,color) in enumerate(series):
        rects=ax.bar(x+(i-1.5)*width,values,width,color=color,label=label,zorder=3)
        for r,v in zip(rects,values): ax.text(r.get_x()+r.get_width()/2,v+.0024,f'{v:.4f}',ha='center',va='bottom',fontsize=9.2,weight='bold')
    ax.set_xticks(x,['0 分钟','120 分钟']); ax.set_ylim(0,.225); ax.set_ylabel('RMSE（Si 百分点）'); ax.set_title('真实外层冻结最终测试 RMSE（Si 百分点）',pad=11); grid(ax); legend(ax,'upper left',2)
    save(fig,'outer',out)


def nested_chart(out):
    fig,axes=plt.subplots(2,2,figsize=(9.0,5.1),sharey=True)
    labels=['A0 Agent','外部 FLAML','固定规则','固定 PLS']; colors=[TEAL,BLUE,ORANGE,SLATE]
    for ax,(lag,fold) in zip(axes.flat,[(0,'fold1'),(0,'fold2'),(120,'fold1'),(120,'fold2')]):
        r=nested(lag,fold)['strategies']; values=[r[k]['holdout_rmse']['mean'] for k in ['A0_full_agent','A7_external_automl','A8_fixed_rules','A9_no_agent']]
        bars(ax,values,labels,colors,width=.64,limit=.32)
        ax.set_title(f'{lag} 分钟 / {"折1" if fold=="fold1" else "折2"}',pad=8)
        ax.set_ylabel('RMSE（Si 百分点）')
    fig.suptitle('真实嵌套 E8：四种策略 RMSE（Si 百分点）',fontsize=14,weight='bold',y=.99)
    fig.tight_layout(rect=(0,0,1,.95),h_pad=1.4,w_pad=1.2)
    save(fig,'nested',out)


def diagnosis(out):
    fig,axes=plt.subplots(1,2,figsize=(9.0,3.7))
    labels=['混合 Agent','固定规则','统计诊断']; x=np.arange(3); width=.28
    summary=MATRIX['synthetic']['E1']['summary']; keys=['agent_hybrid','fixed_rules','statistical']
    for i,(metric,label,color) in enumerate([('accuracy','主因准确率',TEAL),('cause_recall','原因召回',BLUE)]):
        vals=[summary[k][metric] for k in keys]; b=axes[0].bar(x+(i-.5)*width,vals,width,label=label,color=color,zorder=3)
        for r,v in zip(b,vals): axes[0].text(r.get_x()+r.get_width()/2,v+.025,f'{v:.2f}',ha='center',fontsize=9.2,weight='bold')
    axes[0].set_xticks(x,labels); axes[0].set_ylim(0,1.2); axes[0].set_title('E1 诊断对照',pad=9); legend(axes[0],'upper right',2); grid(axes[0])
    scenarios=['lag_hidden','missing_sensor','sensor_noise']; labels=['隐藏滞后','缺失传感器','传感器噪声']; x=np.arange(3)
    rows=MATRIX['synthetic']['E1']['interventions']['rows']
    for i,(field,label,color) in enumerate([('baseline','干预前',SLATE),('intervention','干预后',TEAL)]):
        vals=[sum(r[field]['test']['rmse'] for r in rows if r['scenario']==s)/3 for s in scenarios]
        b=axes[1].bar(x+(i-.5)*width,vals,width,label=label,color=color,zorder=3)
        for r,v in zip(b,vals): axes[1].text(r.get_x()+r.get_width()/2,v+.025,f'{v:.3f}',ha='center',fontsize=9.2,weight='bold')
    axes[1].set_xticks(x,labels); axes[1].set_ylim(0,.9); axes[1].set_title('E1 针对性干预',pad=9); axes[1].set_ylabel('RMSE'); legend(axes[1],'upper right',2); grid(axes[1])
    fig.tight_layout(w_pad=2.0); save(fig,'diagnosis',out)


def knowledge(out):
    fig,axes=plt.subplots(1,2,figsize=(9.0,3.6))
    vals=[smean('E4',k) for k in ['raw_current','data_lag','process_feature','constrained','graybox_oracle']]
    bars(axes[0],vals,['原始当前','数据滞后','工艺特征','非负约束','灰箱 oracle'],[SLATE,BLUE,TEAL,PURPLE,ORANGE],limit=1.05)
    axes[0].set_title('E4 已知方程（RMSE）',pad=9); axes[0].set_ylabel('RMSE')
    rows=MATRIX['synthetic']['E5']['routing']; vals=[sum(x['metrics'][k]['rmse'] for x in rows)/3 for k in ['global','fixed_multimodel_oracle','dynamic_router']]
    bars(axes[1],vals,['全局','固定多模型','动态路由'],[SLATE,ORANGE,TEAL],limit=.48)
    axes[1].set_title('E5 可观测工况路由（RMSE）',pad=9); axes[1].set_ylabel('RMSE')
    fig.tight_layout(w_pad=2.0); save(fig,'knowledge',out)


def events(out):
    fig,axes=plt.subplots(1,2,figsize=(9.0,3.7))
    scenarios=['steady','load_change','phase_switch','slow_drift','abrupt_disturbance','recovery']; labels=['稳态','负荷变化','阶段切换','缓慢漂移','突发扰动','恢复']; x=np.arange(len(labels)); width=.18
    for i,(k,label,color) in enumerate([('global','全局',SLATE),('S3_online_residual','S3 在线',TEAL),('drift_retrain','漂移后重训',ORANGE),('fixed_multimodel_oracle','固定 oracle',PURPLE)]):
        vals=[smean('E5',k,s) for s in scenarios]; axes[0].bar(x+(i-1.5)*width,vals,width,label=label,color=color,zorder=3)
    axes[0].set_xticks(x,labels,rotation=15,ha='right'); axes[0].set_ylim(0,.82); axes[0].set_ylabel('RMSE'); axes[0].set_title('E5 各场景 RMSE',pad=9); legend(axes[0],'upper right',2); grid(axes[0])
    rows=MATRIX['synthetic']['E5']['rows']; nonsteady=scenarios[1:]; xx=np.arange(len(nonsteady)); f1=[float(event(s,'f1')) for s in nonsteady]; delays=[float(event(s,'detection_delay_rows')) for s in nonsteady]
    axes[1].bar(xx-.18,f1,.34,color=TEAL,label='事件 F1',zorder=3); axes[1].set_ylim(0,1.15); axes[1].set_ylabel('事件 F1',color=TEAL); axes[1].tick_params(axis='y',colors=TEAL); axes[1].set_xticks(xx,labels[1:],rotation=15,ha='right'); grid(axes[1])
    ax2=axes[1].twinx(); ax2.plot(xx,delays,color=ORANGE,marker='o',linewidth=2,label='检测延迟（行）'); ax2.set_ylim(0,100); ax2.set_ylabel('检测延迟（行）',color=ORANGE); ax2.tick_params(axis='y',colors=ORANGE); ax2.spines['top'].set_visible(False); ax2.spines['right'].set_color(ORANGE)
    for a,v in zip(xx,f1): axes[1].text(a-.18,v+.025,f'{v:.2f}',ha='center',fontsize=8,weight='bold')
    for a,v in zip(xx,delays): ax2.text(a,v+3,f'{v:.0f}',ha='center',fontsize=8,color=ORANGE,weight='bold')
    axes[1].set_title('E5 事件 F1 与检测延迟',pad=9)
    fig.tight_layout(w_pad=2.0); save(fig,'events',out)


def transfer_chart(out):
    fig,axes=plt.subplots(1,3,figsize=(10.0,3.55),sharey=True)
    budgets=[0,20,100,200]
    for ax,(s,title) in zip(axes,[('target_shift','E6 目标偏移'),('covariate_shift','E6 协变量偏移'),('regime_change','E6 工况变化')]):
        for method,label,color,style,marker,lw in [('T1_direct','T1 直传',SLATE,'--','o',3.1),('T2_fine_tune','T2 微调',ORANGE,'-','s',2),('T0_from_scratch','T0 重训',PURPLE,':','D',2),('capability_planner','能力规划',TEAL,'-','^',1.5)]:
            vals=[transfer(s,b,method) for b in budgets]; xx=[i for i,v in enumerate(vals) if v!='—']; yy=[float(vals[i]) for i in xx]; ax.plot(xx,yy,marker=marker,markersize=5 if method!='capability_planner' else 4,linewidth=lw,linestyle=style,color=color,label=label)
        ax.set_xticks(range(4),budgets); ax.set_xlabel('目标标签预算'); ax.set_title(title,pad=9); ax.set_ylim(0,.46); ax.set_ylabel('RMSE'); grid(ax); legend(ax,'upper right')
    fig.tight_layout(w_pad=1.4); save(fig,'transfer',out)


def safety(out):
    fig,axes=plt.subplots(1,2,figsize=(9.0,3.65))
    delays=[0,3,6]; x=np.arange(3); width=.18
    for i,(k,label,color) in enumerate([('static','静态',SLATE),('S3_online_residual','S3 在线',TEAL),('ungated_wrong_update','无门控错误',CORAL),('gated','门控',ORANGE)]):
        vals=[float(runtime(d,k)) for d in delays]; axes[0].bar(x+(i-1.5)*width,vals,width,label=label,color=color,zorder=3)
    axes[0].set_xticks(x,delays); axes[0].set_xlabel('标签延迟（行）'); axes[0].set_ylabel('RMSE'); axes[0].set_ylim(0,1.3); axes[0].set_title('E7 合成：模型 RMSE',pad=9); legend(axes[0],'upper right',2); grid(axes[0])
    vals=[sum(r['gate']['wrong_live_fraction'] for r in MATRIX['synthetic']['E7']['rows'] if r['label_delay_rows']==d)/3 for d in delays]
    bars(axes[1],vals,['0','3','6'],[TEAL,ORANGE,CORAL],limit=.012)
    axes[1].set_xlabel('标签延迟（行）'); axes[1].set_ylabel('错误输出占比'); axes[1].set_title('E7 合成：门控错误输出占比',pad=9)
    axes[1].text(1,.0111,'各延迟 3/3 回退',ha='center',fontsize=8,color=SLATE)
    fig.tight_layout(w_pad=2.0); save(fig,'safety',out)


PRED_COLORS = {'PLS': SLATE, 'Agent': TEAL, 'Manual': ORANGE}
PRED_STYLES = {'PLS': '--', 'Agent': '-', 'Manual': ':'}


def prediction_trajectory(out):
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 3.9), sharey=True)
    for ax, lag in zip(axes, [0, 120]):
        truth = frame(lag, 'PLS')[['y_true']].rolling('7D', min_periods=10).mean()['y_true']
        ax.plot(truth.index, truth, color=NAVY, linewidth=2.1, label='真实值', zorder=4)
        for model in MODELS[lag]:
            d = frame(lag, model)
            sm = d['y_pred'].rolling('7D', min_periods=10).mean()
            ax.plot(sm.index, sm, color=PRED_COLORS[model], linestyle=PRED_STYLES[model], linewidth=1.8 if model=='Agent' else 1.4, label=LABELS[model], zorder=3)
        ax.axvspan(ZOOM_START, ZOOM_END, color='#FEE2E2', alpha=.65, zorder=0)
        ax.text(pd.Timestamp('2016-01-11 12:00'), 1.58, '1月8–15日\n事后诊断窗口', ha='center', va='center', fontsize=8.2, color=CORAL, weight='bold')
        ax.set_ylim(.25, 1.7); ax.set_ylabel('Si（%）'); ax.set_title(f'{lag} 分钟 / 7日滚动均值', pad=9)
        ax.xaxis.set_major_locator(mdates.MonthLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m')); ax.tick_params(axis='x', labelrotation=25); grid(ax); legend(ax, 'upper left', 2)
    fig.suptitle('真实值与预测轨迹：全测试期（7日滚动均值）', fontsize=14, weight='bold', y=.99)
    fig.tight_layout(rect=(0,0,1,.94), w_pad=1.3); save(fig, 'prediction_trajectory', out)


def prediction_zoom(out):
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 3.9), sharey=True)
    for ax, lag in zip(axes, [0, 120]):
        truth = frame(lag, 'PLS').loc[ZOOM_START:ZOOM_END, 'y_true']
        ax.plot(truth.index, truth, color=NAVY, linewidth=1.8, label='真实值', zorder=4)
        for model in MODELS[lag]:
            d = frame(lag, model).loc[ZOOM_START:ZOOM_END]
            ax.plot(d.index, d['y_pred'], color=PRED_COLORS[model], linestyle=PRED_STYLES[model], linewidth=1.5 if model=='Agent' else 1.2, label=LABELS[model], zorder=3)
        hi = truth.idxmax(); lo = truth.idxmin()
        ax.scatter([hi,lo], [truth.loc[hi],truth.loc[lo]], color=CORAL, s=25, zorder=5)
        ax.annotate(f'{truth.loc[hi]:.2f}', (hi,truth.loc[hi]), xytext=(8,-13), textcoords='offset points', fontsize=8.5, color=CORAL, weight='bold')
        ax.annotate(f'{truth.loc[lo]:.2f}', (lo,truth.loc[lo]), xytext=(8,9), textcoords='offset points', fontsize=8.5, color=CORAL, weight='bold')
        ax.set_ylim(-.1,3.3); ax.set_ylabel('Si（%）'); ax.set_title(f'{lag} 分钟 / 原始逐点（n={len(truth)}）', pad=9)
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=1)); ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d')); ax.tick_params(axis='x', labelrotation=25); grid(ax); legend(ax, 'upper left', 2)
    fig.suptitle('2016-01-08 至 2016-01-15：原始预测轨迹放大', fontsize=14, weight='bold', y=.99)
    fig.tight_layout(rect=(0,0,1,.94), w_pad=1.3); save(fig, 'prediction_zoom', out)


def prediction_parity(out):
    fig, axes = plt.subplots(2, 2, figsize=(9.3, 6.0), sharex=True, sharey=True)
    last = None
    for row, lag in enumerate([0,120]):
        for col, model in enumerate(['PLS','Agent']):
            ax = axes[row,col]; d = frame(lag, model); m = metrics(d)
            last = ax.hexbin(d['y_true'], d['y_pred'], gridsize=48, extent=(0,3.2,0,3.2), mincnt=1, cmap='Blues', norm=LogNorm(vmin=1,vmax=250), linewidths=0)
            ax.plot([0,3.2],[0,3.2],color=ORANGE,linestyle='--',linewidth=1.3,label='y = x')
            ax.set_xlim(0,3.2); ax.set_ylim(0,3.2); ax.set_aspect('equal',adjustable='box'); ax.set_title(f'{lag} 分钟 / {LABELS[model]}',pad=8)
            ax.set_xlabel('真实 Si（%）'); ax.set_ylabel('预测 Si（%）'); grid(ax)
            ax.text(.04,.94,f'RMSE {m["rmse"]:.4f}  |  R² {m["r2"]:.4f}\nn = {m["n"]:,}',transform=ax.transAxes,ha='left',va='top',fontsize=8.8,color=NAVY,bbox={'facecolor':'white','edgecolor':'none','alpha':.86,'pad':3})
    fig.suptitle('真实值–预测值一致性：散点密度与 y = x 参考线', fontsize=14, weight='bold', y=.99)
    fig.subplots_adjust(left=.08,right=.88,bottom=.09,top=.90,hspace=.34,wspace=.20)
    cax=fig.add_axes([.91,.18,.018,.62]); cb=fig.colorbar(last,cax=cax); cb.set_label('点数（对数）',fontsize=9); cb.ax.tick_params(labelsize=8)
    save(fig, 'prediction_parity', out)


def prediction_error_distribution(out):
    fig, axes = plt.subplots(2, 2, figsize=(10.0, 5.3))
    for col, lag in enumerate([0,120]):
        ax_kde=axes[0,col]; ax_ecdf=axes[1,col]
        for model in MODELS[lag]:
            d=frame(lag,model); e=d['error'].to_numpy(); ae=np.sort(d['abs_error'].to_numpy()); m=metrics(d); color=PRED_COLORS[model]; style=PRED_STYLES[model]
            grid_x=np.linspace(-.6,.6,700); kde=gaussian_kde(e); ax_kde.plot(grid_x,kde(grid_x),color=color,linestyle=style,linewidth=1.8,label=LABELS[model])
            yy=np.arange(1,len(ae)+1)/len(ae); ax_ecdf.plot(ae,yy,color=color,linestyle=style,linewidth=1.8,label=LABELS[model])
        ax_kde.axvline(0,color=NAVY,linestyle=':',linewidth=1.1); ax_kde.set_xlim(-.6,.6); ax_kde.set_ylim(0,7.5); ax_kde.set_title(f'{lag} 分钟 / 残差密度（中央区间）',pad=8); ax_kde.set_xlabel('残差 = 预测 − 真实'); ax_kde.set_ylabel('密度'); grid(ax_kde); legend(ax_kde,'upper right',2)
        ax_ecdf.set_xlim(0,.6); ax_ecdf.set_ylim(0,1.02); ax_ecdf.set_title(f'{lag} 分钟 / 绝对误差 ECDF',pad=8); ax_ecdf.set_xlabel('绝对误差（Si 百分点）'); ax_ecdf.set_ylabel('累计比例'); ax_ecdf.axhline(.90,color='#CBD5E1',linestyle=':',linewidth=.8); ax_ecdf.axhline(.95,color='#CBD5E1',linestyle=':',linewidth=.8); grid(ax_ecdf); legend(ax_ecdf,'lower right',2)
        ma=metrics(frame(lag,'Agent')); mp=metrics(frame(lag,'PLS')); ax_ecdf.text(.98,.20,f'P90 Agent {ma["p90_abs_error"]:.3f} / PLS {mp["p90_abs_error"]:.3f}\nP95 Agent {ma["p95_abs_error"]:.3f} / PLS {mp["p95_abs_error"]:.3f}',transform=ax_ecdf.transAxes,ha='right',va='bottom',fontsize=8.2,color=NAVY,bbox={'facecolor':'white','edgecolor':'none','alpha':.85,'pad':3})
    fig.suptitle('残差分布与尾部误差：KDE + ECDF', fontsize=14, weight='bold', y=.99)
    fig.tight_layout(rect=(0,0,1,.94),h_pad=1.4,w_pad=1.4); save(fig, 'prediction_error_distribution', out)


def prediction_rolling(out):
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 3.9), sharey=True)
    for ax, lag in zip(axes,[0,120]):
        for model in MODELS[lag]:
            d=frame(lag,model); r=rolling_rmse(d); ax.plot(r.index,r,color=PRED_COLORS[model],linestyle=PRED_STYLES[model],linewidth=1.8 if model=='Agent' else 1.4,label=LABELS[model])
            if model=='Agent':
                peak=r.idxmax(); ax.scatter([peak],[r.loc[peak]],color=CORAL,s=25,zorder=5); ax.annotate(f'峰值 {r.loc[peak]:.3f}',(peak,r.loc[peak]),xytext=(8,8),textcoords='offset points',fontsize=8.5,color=CORAL,weight='bold')
        ax.axvspan(ZOOM_START,ZOOM_END,color='#FEE2E2',alpha=.45,zorder=0); ax.set_ylim(0,.8); ax.set_ylabel('滚动 RMSE（Si 百分点）'); ax.set_title(f'{lag} 分钟 / 14日窗口（≥20 点）',pad=9)
        ax.xaxis.set_major_locator(mdates.MonthLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m')); ax.tick_params(axis='x',labelrotation=25); grid(ax); legend(ax,'upper left',2)
    fig.suptitle('14日滚动 RMSE：时间稳定性与峰值窗口', fontsize=14, weight='bold', y=.99)
    fig.tight_layout(rect=(0,0,1,.94),w_pad=1.3); save(fig,'prediction_rolling',out)


def prediction_monthly(out):
    fig, axes = plt.subplots(1, 2, figsize=(10.0, 3.8))
    months=pd.period_range('2015-10','2016-05',freq='M').to_timestamp(); last=None
    for ax, lag in zip(axes,[0,120]):
        models=list(MODELS[lag]); values=[]; counts=None
        for model in models:
            m=monthly_rmse(frame(lag,model)); values.append([m.loc[month,'rmse'] for month in months]); counts=[int(m.loc[month,'n']) for month in months]
        arr=np.array(values); last=ax.imshow(arr,cmap='YlOrRd',vmin=.07,vmax=.50,aspect='auto')
        ax.set_xticks(np.arange(len(months)),[f'{x:%Y-%m}\nn={n}' for x,n in zip(months,counts)],rotation=0,fontsize=8.3); ax.set_yticks(np.arange(len(models)),[LABELS[m] for m in models]); ax.set_title(f'{lag} 分钟 / 月度 RMSE',pad=9)
        for i in range(arr.shape[0]):
            for j in range(arr.shape[1]):
                v=arr[i,j]; ax.text(j,i,f'{v:.3f}',ha='center',va='center',fontsize=8.8,color='white' if v>.30 else NAVY,weight='bold')
        ax.set_xlabel('月份 / 样本数'); ax.tick_params(axis='both',length=0)
    fig.suptitle('月度 RMSE 热力图：分段表现与样本数', fontsize=14, weight='bold', y=.99)
    fig.tight_layout(rect=(0,0,.93,.94),w_pad=1.5); cax=fig.add_axes([.95,.19,.015,.62]); cb=fig.colorbar(last,cax=cax); cb.set_label('RMSE',fontsize=9); cb.ax.tick_params(labelsize=8)
    save(fig,'prediction_monthly',out)


def generate(out: Path, fonts: tuple[Path, Path]):
    out.mkdir(parents=True,exist_ok=True); setup(fonts)
    for fn in [architecture,outer,prediction_trajectory,prediction_zoom,prediction_parity,prediction_error_distribution,prediction_rolling,prediction_monthly,nested_chart,diagnosis,knowledge,events,transfer_chart,safety]: fn(out)
