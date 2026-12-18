from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Variant:
    variant: str
    module: str
    benchmark: str
    description: str
    executable: bool = True
    literal_llm: bool = False


VARIANTS = [
    Variant("A0_full", "full", "all", "Deterministic capability-aware orchestration with numerical tools, independent gate and rollback."),
    Variant("A1_no_capability", "Model Capability Profile", "retrieval + transfer", "Remove model capability profile; name/category retrieval and no transfer-tool capability metadata."),
    Variant("A2_no_feature_knowledge", "Feature/Process Knowledge", "missingness", "Remove training importance/critical groups; use only global missing-fraction buckets for policy selection."),
    Variant("A3_no_transfer_agent", "Transfer Agent", "transfer", "Replace transfer strategy selection with frozen direct source transfer T1."),
    Variant("A4_no_adaptation_agent", "Adaptation Agent", "missingness", "Replace adaptive action selection with fixed train-only median imputation."),
    Variant("A5_no_gate", "Evaluation Gate", "lifecycle", "Disable independent admission constraints; finite/shape checks remain for runnable candidates; shared runtime output safety remains."),
    Variant("A6_no_uncertainty", "Uncertainty Estimation", "lifecycle", "Disable interval calibration and the interval-coverage admission constraint; observed-error risk remains available."),
    Variant("A7_no_rollback", "Rollback", "lifecycle", "Keep monitoring and gate, but suppress rollback actions after persistent degradation."),
    Variant("A8_rules", "LLM Agent replaced by rules", "transfer + missingness + lifecycle", "Executable deterministic-to-fixed-rule proxy; literal LLM-to-rule is separately marked not configured.", literal_llm=False),
    Variant("A9_planning_only", "Professional algorithm tools", "operator execution", "Generate plans but do not execute numerical tools; no downstream numerical output is claimed."),
]


def variant_catalog() -> list[dict[str, Any]]:
    return [{"variant": item.variant, "module": item.module, "benchmark": item.benchmark, "description": item.description, "executable": item.executable, "literal_llm": item.literal_llm} for item in VARIANTS]


def lifecycle_config(variant: str, base: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    cfg = dict(base)
    if variant == "A0_full":
        return "S5_gated", cfg
    if variant == "A5_no_gate":
        return "S5_gated", {**cfg, "gate_mode": "disabled"}
    if variant == "A6_no_uncertainty":
        return "S5_gated", {**cfg, "require_interval_coverage": False, "uncertainty_enabled": False}
    if variant == "A7_no_rollback":
        return "S5_gated", {**cfg, "rollback_enabled": False}
    if variant == "A8_rules":
        return "S5_gated", {**cfg, "lifecycle_planner": "periodic"}
    if variant in ("S0_static", "S3_online", "S4_shadow"):
        return variant, cfg
    raise ValueError(f"Unknown lifecycle variant: {variant}")
