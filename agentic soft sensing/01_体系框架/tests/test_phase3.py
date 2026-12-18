import numpy as np
import pandas as pd

from agentic_soft_sensing.adaptation.experiment import _method_metrics
from agentic_soft_sensing.adaptation.missingness import Scenario, apply_mask, generate_mask, group_count, importance_selection, process_groups, scenarios
from agentic_soft_sensing.adaptation.planner import adaptive_actions, calibrate_policy, risk_scores, rule_actions, state_features
from agentic_soft_sensing.adaptation.strategies import GroupImputers, SubsetBank, training_importance
from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.registry import feature_set_features


CFG = load_yaml("phase3.yaml")["phase3"]
GROUPS = process_groups(feature_set_features("mendeley_v1"))


def test_scenario_grid_and_group_counts():
    grid = scenarios(CFG)
    assert len(grid) == 132
    assert {item.mechanism for item in grid} == {"mcar", "continuous", "structural", "importance", "joint"}
    assert [group_count(r, 27) for r in (0.10, 0.20, 0.30, 0.50)] == [3, 5, 8, 14]


def test_group_mask_preserves_protected_features_and_is_reproducible():
    groups = ["a", "b", "c"]
    features = ["latest__a", "latest__b", "latest__c", "mean6h__a", "mean6h__b", "mean6h__c", "last_si", "sensor_age_minutes"]
    frame = pd.DataFrame({name: np.arange(10.0) for name in features})
    mask = np.zeros((10, 3), dtype=bool); mask[:, 1] = True
    X = apply_mask(frame, features, groups, mask)
    assert X.latest__b.isna().all() and X.mean6h__b.isna().all()
    assert X.latest__a.notna().all() and X.last_si.notna().all() and X.sensor_age_minutes.notna().all()
    assert frame.latest__b.notna().all()


def test_mcar_and_continuous_masks_have_expected_rates():
    times = pd.Series(pd.date_range("2020-01-01", periods=240, freq="h"))
    groups = [f"g{i}" for i in range(10)]
    mcar = generate_mask(times, groups, Scenario("mcar", .3, 42), CFG, groups, 1)
    mcar2 = generate_mask(times, groups, Scenario("mcar", .3, 42), CFG, groups, 1)
    assert np.array_equal(mcar, mcar2)
    assert abs(mcar.mean() - .3) < .04
    continuous = generate_mask(times, groups, Scenario("continuous", .3, 42, window_hours=12), CFG, groups, 1)
    assert (continuous.sum(axis=0) == 72).all()
    assert not np.array_equal(continuous[:, 0], continuous[:, 1])
    assert continuous.any(axis=0).all()


def test_structural_importance_and_joint_masks():
    times = pd.Series(pd.date_range("2020-01-01", periods=100, freq="h"))
    structural = generate_mask(times, GROUPS, Scenario("structural", .20, 42, variant="pressure"), CFG, GROUPS, 1)
    assert structural.sum(axis=0).sum() == 100 * 5
    assert structural.all(axis=0).sum() == 5
    order = list(GROUPS)
    assert set(importance_selection(order, .10, "high")).isdisjoint(importance_selection(order, .10, "low"))
    assert len(importance_selection(order, .10, "medium")) == 3
    joint = generate_mask(times, GROUPS, Scenario("joint", .50, 42, window_hours=48), CFG, order, 1)
    assert joint[:, GROUPS.index("CO2")].all()
    assert np.array_equal(joint[:, GROUPS.index("Ph")], joint[:, GROUPS.index("Pc")])
    assert abs(joint.mean() - .50) < .08


def _synthetic(n=240, groups=("a", "b", "c", "d")):
    rng = np.random.default_rng(7)
    features = []
    data = {}
    for group in groups:
        base = rng.normal(size=n)
        data[f"latest__{group}"] = base
        data[f"mean6h__{group}"] = base * .8 + rng.normal(scale=.2, size=n)
        features.extend([f"latest__{group}", f"mean6h__{group}"])
    for name in ("last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"):
        data[name] = rng.normal(size=n)
        features.append(name)
    frame = pd.DataFrame(data)
    frame["target"] = frame["last_si"] * .5 + frame["latest__a"] * .3 + rng.normal(scale=.1, size=n)
    return frame, features


def test_imputers_are_train_fitted_and_preserve_observed_values():
    frame, features = _synthetic()
    groups = ["a", "b", "c", "d"]
    cfg = {**CFG, "knn_reference_rows": 64, "mice_max_iter": 2, "mice_n_nearest_features": 4}
    imputers = GroupImputers(frame.iloc[:180], features, groups, cfg)
    mask = np.zeros((60, 4), dtype=bool); mask[:, 1] = True; mask[::2, 2] = True
    X = apply_mask(frame.iloc[180:], features, groups, mask)
    for method in ("knn", "mice"):
        result = imputers.transform(method, X, 42)
        assert np.isfinite(result.to_numpy()).all()
        assert np.allclose(result.to_numpy()[X.notna().to_numpy()], X.to_numpy()[X.notna().to_numpy()])
    assert imputers.knn_reference_rows == 64


def test_dynamic_subset_never_selects_a_model_with_missing_required_group():
    frame, features = _synthetic()
    groups = ["a", "b", "c", "d"]
    importance = {"order": groups, "redundancy_top3": {group: [] for group in groups}}
    cfg = {**CFG, "fixed_subset_size": 2, "subset_sizes": [2, 4], "ridge_alpha": 1.0}
    bank = SubsetBank(frame.iloc[:180], frame.iloc[180:], features, groups, importance, cfg)
    mask = np.zeros((60, 4), dtype=bool); mask[:, 0] = True
    X = apply_mask(frame.iloc[180:], features, groups, mask)
    pred, selected = bank.predict(X, mask)
    assert np.isfinite(pred).all()
    for row, model_id in enumerate(selected):
        assert not any(mask[row, groups.index(group)] for group in bank.models[model_id].groups)


def test_rule_policy_risk_and_rejection_metrics():
    groups = ["a", "b", "c", "d"]
    mask = np.zeros((4, 4), dtype=bool); mask[1, 0] = True; mask[2, :2] = True; mask[3, :] = True
    state = state_features(mask, groups, ["a", "b"])
    assert rule_actions(state["missing_fraction"], CFG).tolist() == ["median", "knn", "mice", "mice"]
    y = np.array([0.0, 1.0, 2.0, 3.0])
    pred = np.array([0.0, 1.1, 2.2, 3.3])
    accepted = np.array([True, True, False, False])
    item = _method_metrics(y, pred, accepted, 0.15, CFG)
    assert item["availability"] == .5 and item["accepted_n"] == 2
    assert item["interval_coverage"] == 1.0
    assert item["unsafe_accept_rate"] == 0.0
    assert item["effective_rmse"] > item["accepted_rmse"]


def test_policy_uses_validation_predictions_and_risk_is_bounded():
    groups = ["a", "b", "c", "d"]
    mask = np.zeros((120, 4), dtype=bool); mask[:, 0] = True
    y = np.arange(120.0) / 100
    predictions = {action: y + (0.1 if action == "median" else 0.2) for action in ("median", "knn", "mice", "subset", "label_history")}
    cfg = {**CFG, "minimum_state_rows": 10}
    policy = calibrate_policy([{"mask": mask, "y": y, "predictions": predictions}], groups, ["a"], .1, cfg)
    actions, state = adaptive_actions(mask, groups, ["a"], policy)
    assert set(actions) == {"median"}
    risk = risk_scores(predictions, state, .1, cfg)
    assert np.isfinite(risk).all() and ((risk >= 0) & (risk <= 1)).all()
