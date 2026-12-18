import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.discovery.admission import AdmissionController, AdmissionPolicy, replay_admission
from agentic_soft_sensing.discovery.feedback import FeedbackPolicy, gate_candidate, oof_predictions, run_feedback_discovery, select_stable_fallback
from agentic_soft_sensing.discovery.feedback_workflow import run_feedback_workflow
from agentic_soft_sensing.discovery.knowledge import KnowledgeStore
from agentic_soft_sensing.discovery.evolution import _fit
from agentic_soft_sensing.discovery.simulation import simulate_known_truth


def _data():
    generated = simulate_known_truth(n=700, seed=101, scenario="lag_hidden")
    frame = generated["frame"]
    train = frame[frame.split == "train"].dropna(subset=["target"])
    val = frame[frame.split == "validation"].dropna(subset=["target"])
    return train, val, ["x_lag1", "x_lag2", "x_lag3", "x_lag4", "x_lag5", "x_lag6"]


def test_feedback_oof_is_causal_and_handles_single_feature():
    train, _, _ = _data()
    pred, folds = oof_predictions(train, ["x_current"], "pls8", 3)
    assert np.isnan(pred[:folds[0]["train_rows"]]).all()
    assert np.isfinite(pred[folds[0]["train_rows"]:]).all()
    assert len(folds) == 3 and folds[0]["train_rows"] < folds[-1]["train_rows"]


def test_feedback_selects_from_inner_validation_and_keeps_validator_last():
    train, val, dynamic = _data(); baseline = _fit(train, val, ["x_current"], "fixed_pls", "pls8")
    state = run_feedback_workflow(train, val, ["x_current"], dynamic, baseline, FeedbackPolicy(max_rounds=3, feature_top_k=3, feature_expand_k=6, min_block_wins=3), {}, {"min_rows": 100, "min_validation_improvement": .005, "physical_min": -5, "physical_max": 5}, backend="local")
    assert state["trace"][-1]["node"] == "independent_validator"
    assert state["selection_locked_before_holdout"] is True
    assert state["feedback"]["ledger"]["holdout_used"] is False
    assert state["feedback"]["ledger"]["head_sha256"] == state["feedback"]["ledger"]["events"][-1]["sha256"]
    for i,event in enumerate(state["feedback"]["ledger"]["events"]):
        assert event["previous_sha256"] == (state["feedback"]["ledger"]["events"][i-1]["sha256"] if i else None)
        payload={k:v for k,v in event.items() if k != "sha256"}
        assert len(event["sha256"]) == 64 and event["sha256"] == hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()
    assert len(state["feedback"]["rounds"]) == 3
    assert state["selected_id"] in {"fixed_pls", *state["feedback"]["candidates"]}


def test_independent_rejection_is_written_back_to_knowledge(monkeypatch):
    train,val,dynamic=_data(); baseline=_fit(train,val,["x_current"],"fixed_pls","pls8")
    cid="F1_residual_ridge"
    candidate={"id":cid,"features":["x_current","x_lag3"],"validation":{"rmse":0.0},"validation_predictions":np.full(len(val),-1.0),"gate":{"accepted":True,"reasons":["margin_and_block_wins_met"]}}
    fake={"candidates":{cid:candidate},"selected_id":cid,"fallback_id":"fixed_pls","gate":candidate["gate"],"ledger":{"events":[],"event_count":0,"holdout_used":False},"rounds":[],"residual_ranking":[],"raw_ranking":[],"oof_folds":[]}
    monkeypatch.setattr("agentic_soft_sensing.discovery.feedback_workflow.run_feedback_discovery",lambda *args,**kwargs:fake)
    state=run_feedback_workflow(train,val,["x_current"],dynamic,baseline,FeedbackPolicy(),{},{"min_rows":1,"physical_min":0,"physical_max":5},backend="local")
    assert state["selected_id"] == "fixed_pls" and state["gate"]["reasons"] == ["physical_range_violation"]
    assert state["knowledge_events"][0]["decision"] == "rejected"
    assert "independent_gate:physical_range_violation" in state["knowledge_events"][0]["reasons"]
    assert candidate["independent_rejected"] is True
    assert state["feedback"]["ledger"]["events"][-1]["event"] == "independent_reject"


def test_knowledge_is_temporally_filtered_and_deduplicated(tmp_path):
    path = tmp_path / "knowledge.json"; store = KnowledgeStore(path)
    store.upsert("asset", "fold1", "F1", "2020-01-01", "rejected", ["x"], ["margin"], {})
    store.upsert("asset", "fold2", "F1", "2020-01-02", "rejected", ["x"], ["margin"], {})
    store.upsert("asset", "fold3", "F1", "2020-01-03", "rejected", ["future"], ["margin"], {})
    assert store.snapshot("asset", "2020-01-02")["demote_features"] == ["x"]
    assert store.snapshot("asset", "2020-01-01")["demote_features"] == []
    store.upsert("asset", "fold1", "F1", "2020-01-01", "rejected", ["x"], ["margin"], {})
    store.save(); loaded = KnowledgeStore(path)
    assert loaded.snapshot("asset", "2020-01-02")["event_count"] == 2


def test_shadow_first_rejects_wrong_update_without_live_exposure():
    n = 120; y = np.zeros(n); stable = np.zeros(n); candidate = np.zeros(n); candidate[50:] = .8
    releases = np.arange(n) + 1
    result = replay_admission(y, stable, candidate, releases, 50, AdmissionPolicy(shadow_rows=20, min_improvement=.01, degradation_tolerance=.1, physical_min=-5, physical_max=5))
    assert result["gate"]["state"] == "rejected"
    assert result["gate"]["wrong_live_rows"] == 0
    assert result["gate"]["legacy_wrong_live_rows"] > 0
    assert result["gate"]["legacy_rollback_at"] is not None


def test_good_candidate_can_promote_then_rollback():
    n = 160; y = np.zeros(n); stable = np.full(n, .45); candidate = stable.copy(); candidate[50:90] = 0; candidate[90:] = .8
    releases = np.arange(n) + 1
    result = replay_admission(y, stable, candidate, releases, 50, AdmissionPolicy(shadow_rows=20, min_improvement=.01, degradation_tolerance=.1, physical_min=-5, physical_max=5))
    assert result["gate"]["promoted_at"] is not None
    assert result["gate"]["rollback_at"] is not None
    assert result["gate"]["wrong_deployments"] == 1


def test_admission_cooldown_prevents_immediate_reproposal():
    controller=AdmissionController(AdmissionPolicy(shadow_rows=2,cooldown_rows=10,physical_min=-5,physical_max=5)); controller.propose(0)
    controller.observe(1,0,0,0,1); controller.observe(2,1,0,0,1)
    assert controller.state == "rejected" and not controller.propose(3) and controller.propose(12)


def test_gate_rejects_instability_even_when_mean_improves():
    y = np.zeros(100); baseline = np.ones(100); candidate = np.ones(100); candidate[:75] = 1.1; candidate[75:] = 0
    gate = gate_candidate(y, candidate, baseline, FeedbackPolicy(min_block_wins=3, block_count=4))
    assert gate["block_wins"] == 1 and not gate["accepted"]


def test_stable_fallback_rejects_aggregate_only_winner():
    y = np.zeros(100); baseline = np.ones(100); unstable = np.ones(100); unstable[:75] = 1.1; unstable[75:] = 0
    stable = np.full(100, .9); val = pd.DataFrame({"target": y})
    def row(cid,pred): return {"spec":{"id":cid},"validation":{"rmse":float(np.sqrt(np.mean((y-pred)**2)))},"validation_predictions":pred}
    fixed = {"fixed_pls":row("fixed_pls",baseline),"fixed_rf":row("fixed_rf",unstable),"fixed_ridge":row("fixed_ridge",stable)}
    assert select_stable_fallback(fixed,val,.005,4)["spec"]["id"] == "fixed_ridge"


def test_figure_decisions_are_mapped_to_their_actual_folds(monkeypatch, tmp_path):
    pytest.importorskip("matplotlib")
    from agentic_soft_sensing.discovery import evolution_viz
    captured=[]
    monkeypatch.setattr(evolution_viz,"_save",lambda fig,output,key,pdf,dpi: captured.append(fig))
    selections=[(0,"fold1","F1_residual_pls","shadow_only"),(0,"fold2","fixed_ridge","keep_baseline"),(120,"fold1","fixed_pls","keep_baseline"),(120,"fold2","F1_residual_ridge","shadow_only")]
    rows=[{"release_lag_minutes":lag,"fold":fold,"selected_id":cid,"gate":{"decision":gate},"methods":{"B0_strongest_fixed":{"holdout":{"rmse":.3}}},"raw_ranking":[],"residual_ranking":[]} for lag,fold,cid,gate in selections]
    evolution_viz._feedback_rounds({"rows":rows},None,tmp_path,None,50)
    ax=captured[0].axes[2]
    assert [t.get_text() for t in ax.get_xticklabels()] == ["0m/fold1","0m/fold2","120m/fold1","120m/fold2"]
    labels=[t.get_text() for t in ax.get_yticklabels()]
    assert labels == ["F1 residual PLS","F1 residual Ridge","B1: fixed PLS","B1: fixed Ridge"]
    assert [tuple(c.get_offsets()[0]) for c in ax.collections] == [(0,0),(1,3),(2,2),(3,1)]
    assert [t.get_text() for t in ax.texts] == ["shadow","fallback","fallback","shadow","C"]
    evolution_viz.plt.close(captured[0])
