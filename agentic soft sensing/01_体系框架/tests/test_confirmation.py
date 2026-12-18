import hashlib
import json

import pytest

from agentic_soft_sensing.discovery.confirmation import (
    DEFAULT_SEEDS,
    feedback_summary,
    paired_summary,
    parse_seeds,
    policy_fingerprint,
    runtime_summary,
    selection_summary,
    validate_policy,
    validate_seeds,
)


def test_confirmation_seeds_are_disjoint_and_explicit():
    assert parse_seeds("201,202,203,204,205") == list(DEFAULT_SEEDS)
    validate_seeds(list(DEFAULT_SEEDS), [101, 102, 103])
    with pytest.raises(ValueError, match="overlap"):
        validate_seeds([101, 201, 202], [101, 102, 103])
    with pytest.raises(ValueError):
        parse_seeds("201,201,202")


def test_policy_fingerprint_detects_reference_mismatch():
    hashes = {"configs/evolution.yaml": "a", "src/agentic_soft_sensing/discovery/feedback.py": "b"}
    assert policy_fingerprint(hashes) == hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    with pytest.raises(ValueError, match="differs"):
        validate_policy({"source_hashes": {}, "policy_revision": {"id": "stable_fallback_v2"}}, hashes)


def test_confirmation_summaries_keep_negative_controls_and_paired_deltas():
    rows = []
    for seed in (201, 202, 203):
        for scenario in ("clean", "lag_hidden"):
            f3 = .1 if scenario == "clean" else .2
            rows.append({"seed": seed, "scenario": scenario, "selected_id": "fixed_pls" if scenario == "clean" else "F1_residual_ridge", "methods": {"F3_feedback": {"test": {"rmse": f3}}, "F0_raw_rank": {"test": {"rmse": .1 if scenario == "clean" else .4}}, "A8_fixed_rules": {"test": {"rmse": .1 if scenario == "clean" else .15}}}})
    feedback = feedback_summary(rows, "confirmation")
    assert next(row for row in feedback if row["scenario"] == "clean" and row["method"] == "F3_feedback")["mean"] == pytest.approx(.1)
    selection = selection_summary(rows, "confirmation")
    assert next(row for row in selection if row["scenario"] == "clean")["fallback"] == 3
    paired = paired_summary(rows, "confirmation")
    assert next(row for row in paired if row["scenario"] == "lag_hidden" and row["baseline"] == "F0_raw_rank")["wins"] == 3
    assert next(row for row in paired if row["scenario"] == "lag_hidden" and row["baseline"] == "A8_fixed_rules")["losses"] == 3


def test_runtime_summary_distinguishes_rejection_from_post_promotion_rollback():
    rows = [
        {"scenario": "wrong", "label_delay_rows": 3, "gate": {"state": "rejected", "promoted_at": None, "rollback_at": None, "wrong_live_rows": 0, "legacy_wrong_live_rows": 22, "wrong_live_fraction": 0, "legacy_wrong_live_fraction": 22/600}},
        {"scenario": "good_then_bad", "label_delay_rows": 3, "gate": {"state": "rolled_back", "promoted_at": 517, "rollback_at": 685, "wrong_live_rows": 10, "legacy_wrong_live_rows": 10, "wrong_live_fraction": 10/600, "legacy_wrong_live_fraction": 10/600}},
    ]
    summary = runtime_summary(rows, "confirmation")
    wrong = next(row for row in summary if row["scenario"] == "wrong")
    good = next(row for row in summary if row["scenario"] == "good_then_bad")
    assert wrong["rejected"] == 1 and wrong["shadow_wrong_rows_mean"] == 0
    assert good["promoted"] == 1 and good["rolled_back"] == 1 and good["shadow_wrong_rows_mean"] == 10
