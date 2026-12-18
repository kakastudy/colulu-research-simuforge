import copy
import json

import pandas as pd

from agentic_soft_sensing.config import dataset_config
from agentic_soft_sensing.contracts import TaskSpec
from agentic_soft_sensing.registry import Registry
from agentic_soft_sensing.system.contracts import Scenario
from agentic_soft_sensing.system.external import run_p3_external
from agentic_soft_sensing.system.readiness import external_gate
from agentic_soft_sensing.system.real_experiment import _domain
from agentic_soft_sensing.system.roles import ModelUnderstandingRole, model_manifest


def _ready():
    source = {"dataset_id": "source", "asset_id": "A", "process": "blast_furnace", "target_column": "Si", "target_semantic_id": "silicon", "target_unit": "percent", "forecast_horizon_minutes": 60, "timezone": "UTC", "sensor_timestamp_semantics": "verified_available_at_timestamp", "label_release_time_available": True}
    target = {"dataset_id": "target", "asset_id": "B", "process": "blast_furnace", "target_column": "SI", "target_semantic_id": "silicon", "target_mapping_verified": True, "target_semantic_evidence": ["fixture:verified"], "target_unit": "percent", "forecast_horizon_minutes": 60, "timezone": "Asia/Shanghai", "sensor_timestamp_semantics": "sensor_timestamp_with_verified_availability", "sensor_timestamp_semantics_verified": True, "label_release_policy_approved": True, "feature_mapping_verified": True, "verified_feature_mapping": [{"source_feature": name, "target_feature": name.upper(), "semantic_id": name, "source_unit": "unit", "target_unit": "unit", "source_location": "source", "target_location": "target", "locations_verified": True} for name in ("x1", "x2", "x3")], "license": "research_only", "research_use_allowed": True}
    audit = {"source": {"files": {"source_raw": {"matches_expected": True}}}, "target": {"workbook": {"rows": 2000}, "checks": {"time_unique": True, "time_chronological": True}, "files": {"target_raw": {"matches_expected": True}}}}
    return source, target, audit


def _check(gate, name):
    return next(item for item in gate["checks"] if item["check"] == name)


def test_semantic_ids_alone_do_not_authorize_and_target_kind_is_explicit():
    source, target, audit = _ready()
    target.pop("target_mapping_verified")
    assert not external_gate(source, target, audit)["execution_authorized"]
    assert "target_semantics" in external_gate(source, target, audit)["blockers"]
    target["target_mapping_verified"] = True; target["target_semantic_evidence"] = []
    assert "target_semantics" in external_gate(source, target, audit)["blockers"]
    target["target_semantic_evidence"] = ["fixture:verified"]; target["target_semantic_id"] = "other"
    assert "target_semantics" in external_gate(source, target, audit)["blockers"]
    cfg = dataset_config(); source = cfg["mendeley_blast_furnace"]; target = cfg["zju_ironmaking"]
    assert source["target_semantic_id"] == target["target_semantic_id"] and target["target_mapping_verified"] is True
    assert target["target_unit"] == "unknown" and target["target_unit_evidence"] == []


def test_feature_mapping_requires_semantics_units_locations_and_unique_features():
    source, target, audit = _ready()
    target["verified_feature_mapping"] = ["x1", "x2", "x3"]
    gate = external_gate(source, target, audit)
    assert "feature_mapping" in gate["blockers"] and _check(gate, "feature_mapping")["evidence"]["verified_features"] == 0
    target["verified_feature_mapping"] = _ready()[1]["verified_feature_mapping"]
    target["verified_feature_mapping"][0]["target_unit"] = "unknown"
    assert _check(external_gate(source, target, audit), "feature_mapping")["evidence"]["verified_features"] == 2
    target["verified_feature_mapping"] = _ready()[1]["verified_feature_mapping"]
    target["verified_feature_mapping"][0]["locations_verified"] = False
    assert "feature_mapping" in external_gate(source, target, audit)["blockers"]
    target["verified_feature_mapping"] = _ready()[1]["verified_feature_mapping"]
    target["verified_feature_mapping"][1]["source_feature"] = "x1"
    assert "feature_mapping" in external_gate(source, target, audit)["blockers"]


def test_source_and_target_time_evidence_are_both_required():
    source, target, audit = _ready()
    assert external_gate(source, target, audit)["execution_authorized"]
    source["timezone"] = "unknown"; source["sensor_timestamp_semantics"] = "assumed_available_at_dt"; source["label_release_time_available"] = False
    gate = external_gate(source, target, audit)
    assert {"timezone", "sensor_timestamp_semantics", "label_release_protocol"} <= set(gate["blockers"])
    target["timezone"] = "local"; target["sensor_timestamp_semantics"] = "available_at_timestamp"; target["sensor_timestamp_semantics_verified"] = False; target["label_release_policy_approved"] = False
    gate = external_gate(source, target, audit)
    assert {"timezone", "sensor_timestamp_semantics", "label_release_protocol"} <= set(gate["blockers"])


def test_horizon_and_unit_conversion_require_explicit_protocol():
    source, target, audit = _ready()
    target["forecast_horizon_minutes"] = 120; target["horizon_conversion_verified"] = True
    target["target_unit"] = "fraction"; target["unit_conversion_verified"] = True
    gate = external_gate(source, target, audit)
    assert {"horizon_alignment", "target_units"} <= set(gate["blockers"])
    target["horizon_conversion_protocol"] = "aggregate 2 x 60-minute forecasts"
    target["unit_conversion"] = {}
    assert "target_units" in external_gate(source, target, audit)["blockers"]
    target["unit_conversion"] = {"factor": 100.0, "offset": 0.0}
    assert external_gate(source, target, audit)["execution_authorized"]


def test_hash_mismatch_and_former_si_use_fail_closed():
    source, target, audit = _ready()
    audit["source"]["files"]["source_raw"]["matches_expected"] = False
    target["use_former_si"] = True
    gate = external_gate(source, target, audit)
    assert {"file_integrity", "former_si_if_used"} <= set(gate["blockers"])
    target["use_former_si"] = False
    assert "former_si_if_used" in external_gate(source, target, audit)["warnings"]


def test_current_config_keeps_zju_blocked_after_target_kind_evidence():
    cfg = dataset_config(); source = {"dataset_id": "mendeley_blast_furnace", "process": "blast_furnace", "forecast_horizon_minutes": 60, **cfg["mendeley_blast_furnace"]}; target = {"dataset_id": "zju_ironmaking", "process": "blast_furnace", **cfg["zju_ironmaking"]}
    audit = {"zju_ironmaking": {"workbook": {"rows": 4388}, "checks": {"time_unique": True, "time_chronological": True}, "files": {"raw": {"matches_expected": True}}, "former_si": {"construction_known": False, "availability_known": False}}}
    gate = external_gate(source, target, audit)
    assert gate["status"] == "blocked" and not gate["execution_authorized"]
    assert _check(gate, "target_semantics")["status"] == "pass"
    assert set(gate["blockers"]) == {"target_units", "feature_mapping", "sensor_timestamp_semantics", "label_release_protocol", "timezone", "horizon_alignment"}
    assert gate["warnings"] == ["former_si_if_used"]
    assert gate["cross_device"] and not gate["cross_process"] and not gate["cross_device_run"]


def test_external_preparation_outputs_evidence_but_never_trains(tmp_path, monkeypatch):
    from agentic_soft_sensing.system import external
    source, target, audit = _ready(); gate = external_gate(source, target, audit)
    monkeypatch.setattr(external, "current_external_readiness", lambda *args, **kwargs: copy.deepcopy(gate))
    result = run_p3_external(tmp_path, tmp_path)
    assert result["execution_authorized"] and not result["training_performed"] and not result["merge_performed"] and not result["cross_device_run"]
    assert (tmp_path / "P3_EXTERNAL_READINESS.md").exists()
    assert json.loads((tmp_path / "p3_external_readiness.json").read_text())["gate"]["status"] == "ready_for_external_protocol"
    assert len(pd.read_csv(tmp_path / "p3_external_feature_candidates.csv")) == 10
    assert set(pd.read_csv(tmp_path / "p3_external_feature_candidates.csv")["status"]) == {"candidate", "ambiguous", "excluded"}
    assert len(pd.read_csv(tmp_path / "p3_external_actions.csv")) == 6


def test_real_manifest_requires_known_units_and_marks_r_unknown():
    cfg = {"dataset_id": "mendeley_blast_furnace", "process": "blast_furnace", "asset_id": "evraz_zsmk_blast_furnace", "target": "hot_metal_si", "target_unit": "percent", "physical_bounds": [0, 5], "evidence_kind": "single_device_time_split_controlled", "feature_set_id": "any", "model_id": "ridge"}
    names = ["latest__R", "mean6h__R", "latest__Tc", "last_si"]
    units = {"latest__R": None, "mean6h__R": None, "latest__Tc": "degC", "last_si": "percent"}
    domain = _domain(cfg, names, units, 60); manifest = model_manifest(domain); registry = Registry(models=[manifest])
    assert manifest["require_feature_units"] and manifest["unknown_feature_units"] == ["latest__R", "mean6h__R"]
    assert manifest["feature_units"]["latest__R"] is None and manifest["input_schema"]["feature_units"]["mean6h__R"] is None
    task = TaskSpec("units", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, domain.feature_set_id, domain.feature_names, units, 0, False, domain.feature_semantics, domain.asset_id, domain.process)
    assert registry.check("ridge", task).compatible
    scenario = Scenario.from_config({"id": "clean"})
    role = ModelUnderstandingRole().run(domain, scenario)
    assert role.action == "compatible" and role.evidence["unknown_feature_units"] == ["latest__R", "mean6h__R"]
    wrong = {**units, "latest__Tc": "kelvin"}; missing = {key: value for key, value in units.items() if key != "latest__Tc"}
    for bad in (wrong, missing):
        task = TaskSpec("units", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, domain.feature_set_id, domain.feature_names, bad, 0, False, domain.feature_semantics, domain.asset_id, domain.process)
        assert not registry.check("ridge", task).compatible
