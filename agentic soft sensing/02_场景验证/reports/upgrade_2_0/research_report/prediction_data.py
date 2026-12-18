"""Read-only helpers for V2.0 frozen final-test prediction visualizations."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PREDICTIONS = ROOT / 'test_predictions.csv.gz'

# Seed 42 is shown explicitly. The formal strategy report averages seeds 42/43/44
# for stochastic models; these plots do not create or claim a new ensemble.
MODELS = {
    0: {
        'PLS': 'fixed_pls',
        'Agent': 'model_agent_union_extra_trees',
        'Manual': 'model_manual_extra_trees',
    },
    120: {
        'PLS': 'fixed_pls',
        'Agent': 'fixed_rf',
    },
}
LABELS = {'PLS': '固定 PLS', 'Agent': 'Agent', 'Manual': '手工 / AutoML 风格'}
ZOOM_START = pd.Timestamp('2016-01-08')
ZOOM_END = pd.Timestamp('2016-01-15 23:59:59')


@lru_cache(maxsize=1)
def raw() -> pd.DataFrame:
    d = pd.read_csv(PREDICTIONS, parse_dates=['target_time', 'origin_time'])
    if d.empty or d['target_time'].isna().any() or d['y_true'].isna().any() or d['y_pred'].isna().any():
        raise ValueError('Frozen prediction artifact contains missing required values')
    if d.groupby(['release_lag_minutes', 'candidate_id', 'seed']).size().min() != 2488:
        raise ValueError('Unexpected frozen prediction row count')
    return d


def frame(lag: int, model: str, seed: int = 42) -> pd.DataFrame:
    candidate = MODELS[lag][model]
    d = raw().loc[(raw()['release_lag_minutes'] == lag) & (raw()['candidate_id'] == candidate) & (raw()['seed'] == seed)].copy()
    if len(d) != 2488 or d['target_time'].duplicated().any():
        raise ValueError(f'Unexpected prediction frame: {lag}/{model}/{seed}')
    d = d.sort_values('target_time').set_index('target_time')
    d['error'] = d['y_pred'] - d['y_true']
    d['abs_error'] = d['error'].abs()
    d['squared_error'] = d['error'] ** 2
    return d


def metrics(d: pd.DataFrame) -> dict:
    y = d['y_true'].to_numpy(); p = d['y_pred'].to_numpy(); e = p - y
    sst = float(np.sum((y - y.mean()) ** 2))
    return {
        'n': int(len(d)),
        'rmse': float(np.sqrt(np.mean(e ** 2))),
        'mae': float(np.mean(np.abs(e))),
        'bias': float(np.mean(e)),
        'r2': float(1 - np.sum(e ** 2) / sst),
        'p90_abs_error': float(np.quantile(np.abs(e), .90)),
        'p95_abs_error': float(np.quantile(np.abs(e), .95)),
        'max_abs_error': float(np.max(np.abs(e))),
    }


def rolling_rmse(d: pd.DataFrame, window: str = '14D', min_periods: int = 20) -> pd.Series:
    return d['squared_error'].rolling(window, min_periods=min_periods).mean().pow(.5)


def monthly_rmse(d: pd.DataFrame) -> pd.DataFrame:
    g = d.resample('MS')
    return pd.DataFrame({'n': g.size(), 'rmse': g['squared_error'].mean().pow(.5)})


def export_tables(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    monthly = []
    for lag, models in MODELS.items():
        for model, candidate in models.items():
            d = frame(lag, model)
            row = {'release_lag_minutes': lag, 'model': model, 'candidate_id': candidate, 'seed': 42, **metrics(d)}
            summary.append(row)
            for month, values in monthly_rmse(d).iterrows():
                monthly.append({'release_lag_minutes': lag, 'model': model, 'candidate_id': candidate, 'seed': 42, 'month': month.strftime('%Y-%m'), 'n': int(values['n']), 'rmse': float(values['rmse'])})
    pd.DataFrame(summary).to_csv(out / 'prediction_metrics.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(monthly).to_csv(out / 'prediction_monthly_rmse.csv', index=False, encoding='utf-8-sig')
