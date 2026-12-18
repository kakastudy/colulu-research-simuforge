import numpy as np

from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.agentic.real_benchmark import _scenario_grid


def test_agentic_missing_grid_contains_original_twenty_percent_and_mice():
    cfg = load_yaml("agentic.yaml")["agentic"]["real_benchmark"]
    assert cfg["missing_ratios"] == [.10,.20,.30,.50]
    assert cfg["include_mice_baseline"] is True
    scenarios = _scenario_grid(cfg)
    assert {item.ratio for item in scenarios} == {.10,.20,.30,.50}
    assert {item.mechanism for item in scenarios} == {"mcar","continuous","structural","importance","joint"}


def test_agentic_runtime_config_is_explicit():
    cfg = load_yaml("agentic.yaml")["agentic"]["admission_runtime"]
    assert cfg["enabled"] and cfg["warmup_repeats"] == 1 and cfg["measurement_repeats"] == 3
    assert cfg["max_candidate_inference_ms_per_row"] == 5
    assert cfg["max_candidate_cpu_ms_per_row"] == 5
    assert cfg["max_process_rss_mb"] == 2048
