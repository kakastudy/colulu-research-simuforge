from pathlib import Path

import pytest

from agentic_soft_sensing.config import DEFAULT_DATA_ROOT
from agentic_soft_sensing.data.audit import audit_all
from agentic_soft_sensing.data.features import build_mendeley_features
from agentic_soft_sensing.data.loaders import load_mendeley


@pytest.mark.skipif(not (DEFAULT_DATA_ROOT / "blast_furnace_mendeley/raw/1_blast_furnace_data_first_dataset.xlsx").exists(), reason="Downloaded data not present")
def test_real_data_audit_and_overlap():
    audit = audit_all(DEFAULT_DATA_ROOT)
    assert audit["mendeley"]["process"]["rows"] == 29602
    assert audit["mendeley"]["labels"]["rows"] == 16589
    assert audit["mendeley"]["subset_overlap"]["subset_is_exact_overlap"]
    assert all(file["matches_expected"] for file in audit["mendeley"]["files"].values())
    assert all(file["matches_expected"] for file in audit["zju"]["files"].values())
    assert audit["zju"]["workbook"]["rows"] == 4388
    assert audit["zju"]["former_si"]["exact_previous_target_count"] == 0


@pytest.mark.skipif(not (DEFAULT_DATA_ROOT / "blast_furnace_mendeley/raw/1_blast_furnace_data_first_dataset.xlsx").exists(), reason="Downloaded data not present")
def test_real_feature_builder_is_causal_and_reproducible():
    bundle = load_mendeley(DEFAULT_DATA_ROOT)
    result = build_mendeley_features(bundle, label_release_lag_minutes=120)
    assert len(result.feature_names) == 59
    assert (result.frame.origin_time < result.frame.target_time).all()
    assert result.frame.last_si.notna().all()
    assert result.frame.target_time.is_monotonic_increasing
