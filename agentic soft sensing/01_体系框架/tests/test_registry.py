from agentic_soft_sensing.contracts import TaskSpec
from agentic_soft_sensing.registry import Registry, feature_set_features


def task(**kwargs):
    values = {"task_id": "test", "dataset_id": "mendeley", "target": "hot_metal_si", "target_unit": "percent", "horizon_minutes": 60, "feature_set_id": "mendeley_v1", "available_features": tuple(feature_set_features("mendeley_v1")), "feature_units": {"last_si": "percent"}}
    values.update(kwargs)
    return TaskSpec(**values)


def test_registry_loads_and_validates():
    registry = Registry()
    assert len(registry.models) == 5
    assert len(registry.operators) == 30
    assert "op.knn_imputation" in registry.operators
    assert "op.risk_rejection" in registry.operators
    assert "op.candidate_admission" in registry.operators
    assert "op.rollback_monitor" in registry.operators
    assert registry.model("ridge")["input_schema"]["feature_set"] == "mendeley_v1"
    assert registry.model("ridge")["output_schema"]["unit"] == "percent"
    assert registry.check("ridge", task()).compatible


def test_rejects_missing_feature_target_and_unit():
    registry = Registry()
    assert not registry.check("ridge", task(available_features=("last_si",))).compatible
    assert not registry.check("ridge", task(target="temperature")).compatible
    assert not registry.check("ridge", task(target_unit="ppm")).compatible
    assert not registry.check("ridge", task(feature_units={"last_si": "ppm"})).compatible


def test_persistence_needs_only_released_label():
    registry = Registry()
    assert registry.check("persistence", task(feature_set_id="any", available_features=("last_si",))).compatible
