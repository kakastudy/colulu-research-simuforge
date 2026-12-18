import numpy as np
import pandas as pd

from agentic_soft_sensing.transfer.retrieval import _retrieve
from agentic_soft_sensing.registry import Registry
from agentic_soft_sensing.transfer.experiment import _e2_prediction_frame
from agentic_soft_sensing.transfer.strategies import fit_scratch, fit_fine_tune, make_context, rule_selection


def test_e1_rejects_incompatible_tasks():
    registry = Registry()
    spec = {"task_id": "x", "target": "hot_metal_si", "target_unit": "ppm", "horizon_minutes": 60, "feature_set_id": "mendeley_v1", "available": "full"}
    assert _retrieve("M4_capability_agent", spec, registry)[0] == []
    assert _retrieve("M5_capability_rules", spec, registry)[0] == []


def test_transfer_zero_budget_is_unavailable_for_supervised_strategies():
    X = pd.DataFrame({"a": np.arange(20.0), "b": np.arange(20.0) * 2})
    y = np.arange(20.0) / 10
    context = make_context(X, y, X)
    assert fit_scratch(context, X.iloc[:0], y[:0]) is None
    assert fit_fine_tune(context, X.iloc[:0], y[:0]) is None
    assert context.coral_matrix.shape == (2, 2)
    assert np.isfinite(context.coral_matrix).all()


def test_rule_selection_uses_budget_and_shift():
    assert rule_selection(0, {"mean_shift": 0.2}) == "T4_coral"
    assert rule_selection(0, {"mean_shift": 0.01}) == "T1_direct"
    assert rule_selection(100, {"mean_shift": 0.2}) == "T2_fine_tune"


def test_historical_e2_export_preserves_aliases_and_unavailable_outputs():
    test = pd.DataFrame({"target_time": pd.date_range("2024-01-01", periods=3, freq="h"), "origin_time": pd.date_range("2023-12-31 23:00", periods=3, freq="h"), "target": [.3, .4, .5]}, index=[8, 9, 10])
    predictions = {"T1_direct": np.array([.31, .41, .51]), "T4_coral": np.array([.32, .42, .52])}
    frame = _e2_prediction_frame(test, 0, 0.0, 0, 42, predictions, {"T5_rule_selection": "T4_coral", "T6_agent_selection": "T4_coral"}, "T1_direct")
    assert frame.T0_from_scratch.isna().all() and frame.T2_fine_tune.isna().all()
    assert frame.T5_rule_selection.tolist() == frame.T4_coral.tolist() == frame.T6_agent_selection.tolist()
    assert frame.T6_agent_selection_selected.tolist() == ["T4_coral"] * 3
    assert frame.y_true.tolist() == [.3, .4, .5] and frame.oracle_validation_strategy.tolist() == ["T1_direct"] * 3
