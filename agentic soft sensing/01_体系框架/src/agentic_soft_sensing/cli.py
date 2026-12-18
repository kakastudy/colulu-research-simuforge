import argparse
import json
from pathlib import Path

from .config import DEFAULT_DATA_ROOT, PROJECT_ROOT, load_yaml, project_config
from .data.audit import audit_all
from .evaluation.baseline import run_baseline
from .orchestration.workflow import DeterministicWorkflow, TraceRecorder
from .provenance import environment, git_revision, source_hashes, utc_now, write_json
from .registry import Registry
from .reports.writer import write_phase1_report
from .reports.phase2_writer import write_phase2_report
from .reports.phase3_writer import write_phase3_report
from .reports.phase4_writer import write_phase4_report
from .reports.phase5_writer import write_phase5_report
from .reports.phase6_writer import write_phase6_report
from .reports.p3_writer import write_p3_report
from .reports.p3_real_writer import write_p3_real_report
from .lifecycle.experiment import run_e5
from .ablation.experiment import run_e6
from .system.experiment import run_p3
from .system.real_experiment import run_p3_real
from .system.external import run_p3_external
from .transfer.retrieval import run_e1
from .transfer.experiment import run_e2
from .adaptation.experiment import run_e3
from .intelligence.experiment import run_e4
from .intelligence.llm import LLMConfig, LLMError, configured_client
from .ablation.operators import operator_benchmark as run_operator_benchmark
from .reports.llm_writer import write_llm_benchmark_report
from .agentic.experiment import run_synthetic_ablation
from .agentic.real_benchmark import run_real_focused, run_real_replay
from .agentic.report import write_agentic_report
from .agentic.performance import collect, write_performance
from .agentic.performance_report import write_performance_report, write_tables


def _path(value: str | None, default: Path) -> Path:
    return Path(value).expanduser().resolve() if value else default


def command_audit(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase1")
    audit = audit_all(data_root)
    write_json(output / "data_audit.json", audit)
    print(json.dumps({"mendeley_process_rows": audit["mendeley"]["process"]["rows"], "mendeley_si_rows": audit["mendeley"]["labels"]["rows"], "zju_rows": audit["zju"]["workbook"]["rows"], "mendeley_subset_exact_overlap": audit["mendeley"]["subset_overlap"]["subset_is_exact_overlap"]}, ensure_ascii=False, indent=2))


def command_registry(args) -> None:
    registry = Registry()
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase1")
    write_json(output / "registry_snapshot.json", registry.snapshot())
    print(json.dumps({"models": list(registry.models), "operators": list(registry.operators)}, ensure_ascii=False, indent=2))


def command_baseline(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase1")
    artifacts = _path(args.artifacts, PROJECT_ROOT / "artifacts" / "phase1")
    lags = [int(value) for value in args.release_lags.split(",")] if args.release_lags else None
    models = args.models.split(",") if args.models else None
    result = run_baseline(data_root, output, artifacts, release_lags=lags, model_ids=models, seed=args.seed)
    print(json.dumps([{k: row[k] for k in ("model_id", "release_lag_minutes", "test")} for row in result["results"]], ensure_ascii=False, indent=2))


def command_phase1(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase1")
    artifacts = _path(args.artifacts, PROJECT_ROOT / "artifacts" / "phase1")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    audit = workflow.run("data_audit", lambda: audit_all(data_root), data_root=str(data_root))
    write_json(output / "data_audit.json", audit)
    registry = workflow.run("registry_validation", Registry)
    write_json(output / "registry_snapshot.json", registry.snapshot())
    baseline = workflow.run("baseline", lambda: run_baseline(data_root, output, artifacts, seed=args.seed, trace=trace), seed=args.seed)
    write_phase1_report(output / "PHASE1_REPORT.md", audit, baseline, registry.snapshot())
    manifest = {"run_id": utc_now(), "phase": "phase1_foundation", "data_root": str(data_root), "seed": args.seed, "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "config": project_config(), "artifacts": {"audit": str(output / "data_audit.json"), "baseline": str(output / "baseline_results.json"), "registry": str(output / "model_registry.json"), "trace": str(output / "trace.jsonl"), "report": str(output / "PHASE1_REPORT.md")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"Phase 1 completed. Report: {output / 'PHASE1_REPORT.md'}")


def command_phase2(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase1" / "PHASE1_REPORT.md").exists():
        raise RuntimeError("Phase 1 must be completed before Phase 2")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase2")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    e1 = workflow.run("e1_retrieval", lambda: run_e1(output))
    e2 = workflow.run("e2_transfer", lambda: run_e2(data_root, output, prediction_path=output / "e2_test_predictions.csv.gz"))
    write_phase2_report(output / "PHASE2_REPORT.md", e1, e2)
    manifest = {"run_id": utc_now(), "phase": "phase2_transfer", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"e1": str(output / "e1_results.json"), "e2": str(output / "e2_results.json"), "e2_predictions": str(output / "e2_test_predictions.csv.gz"), "report": str(output / "PHASE2_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"Phase 2 completed. Report: {output / 'PHASE2_REPORT.md'}")


def command_phase3(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase2" / "PHASE2_REPORT.md").exists():
        raise RuntimeError("Phase 2 must be completed before Phase 3")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase3")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    e3 = workflow.run("e3_missingness", lambda: run_e3(data_root, output, trace=trace))
    write_phase3_report(output / "PHASE3_REPORT.md", e3)
    manifest = {"run_id": utc_now(), "phase": "phase3_adaptation", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "e3_results.json"), "summary": str(output / "e3_summary.csv"), "risk_coverage": str(output / "e3_risk_coverage.csv"), "predictions": str(output / "e3_test_predictions.csv.gz"), "report": str(output / "PHASE3_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"Phase 3 completed. Report: {output / 'PHASE3_REPORT.md'}")


def command_phase4(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase3" / "PHASE3_REPORT.md").exists():
        raise RuntimeError("Phase 3 must be completed before Phase 4")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase4")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    client = configured_client() if getattr(args, "llm", False) else None
    e4 = workflow.run("e4_intelligence", lambda: run_e4(data_root, output, trace=trace, llm_client=client))
    write_phase4_report(output / "PHASE4_REPORT.md", e4)
    manifest = {"run_id": utc_now(), "phase": "phase4_intelligence", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "e4_results.json"), "diagnosis": str(output / "e4_diagnosis_summary.csv"), "uncertainty": str(output / "e4_uncertainty_summary.csv"), "operators": str(output / "e4_operator_summary.csv"), "report": str(output / "PHASE4_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"Phase 4 completed. Report: {output / 'PHASE4_REPORT.md'}")


def command_phase5(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase4" / "PHASE4_REPORT.md").exists():
        raise RuntimeError("Phase 4 must be completed before Phase 5")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase5")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    e5 = workflow.run("e5_lifecycle", lambda: run_e5(data_root, output, trace=trace))
    write_phase5_report(output / "PHASE5_REPORT.md", e5)
    manifest = {"run_id": utc_now(), "phase": "phase5_lifecycle", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "e5_results.json"), "summary": str(output / "e5_summary.csv"), "decisions": str(output / "e5_decisions.csv"), "predictions": str(output / "e5_predictions.csv.gz"), "report": str(output / "PHASE5_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"Phase 5 completed. Report: {output / 'PHASE5_REPORT.md'}")


def command_phase6(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase5" / "PHASE5_REPORT.md").exists():
        raise RuntimeError("Phase 5 must be completed before E6")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "phase6")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    client = configured_client() if getattr(args, "llm", False) else None
    e6 = workflow.run("e6_ablation_generalization_efficiency", lambda: run_e6(data_root, output, trace=trace, llm_client=client))
    write_phase6_report(output / "PHASE6_REPORT.md", e6)
    manifest = {"run_id": utc_now(), "phase": "e6_ablation_generalization_efficiency", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "e6_results.json"), "statistics": str(output / "e6_statistics.csv"), "lifecycle": str(output / "e6_lifecycle_detail.csv"), "predictions": str(output / "e6_lifecycle_predictions.csv.gz"), "report": str(output / "PHASE6_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"E6 completed. Report: {output / 'PHASE6_REPORT.md'}")


def command_p3(args) -> None:
    if not (PROJECT_ROOT / "reports" / "phase6" / "PHASE6_REPORT.md").exists():
        raise RuntimeError("E6 must be completed before P3")
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "p3")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    p3 = workflow.run("p3_system_integration_and_external_readiness", lambda: run_p3(data_root, output, trace=trace))
    write_p3_report(output / "P3_REPORT.md", p3)
    manifest = {"run_id": utc_now(), "phase": "p3_system_integration_and_external_readiness", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "p3_results.json"), "summary": str(output / "p3_system_summary.csv"), "external": str(output / "p3_external_checks.csv"), "knowledge": str(output / "p3_knowledge.csv"), "report": str(output / "P3_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"P3 system integration completed. External status: {p3['external_readiness']['status']}. Report: {output / 'P3_REPORT.md'}")


def command_p3_real(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "p3_real")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    result = workflow.run("p3_real_system_integration", lambda: run_p3_real(data_root, output, trace=trace))
    write_p3_real_report(output / "P3_REAL_REPORT.md", result)
    manifest = {"run_id": utc_now(), "phase": "p3_real_data_system_integration", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "p3_real_results.json"), "summary": str(output / "p3_real_summary.csv"), "detail": str(output / "p3_real_detail.csv"), "predictions": str(output / "p3_real_predictions.csv.gz"), "external": str(output / "p3_real_external_checks.csv"), "report": str(output / "P3_REAL_REPORT.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"P3 real-data integration completed. Runs: {len(result['rows'])}. Report: {output / 'P3_REAL_REPORT.md'}")


def command_p3_external(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "p3_external")
    trace = TraceRecorder(output / "trace.jsonl")
    workflow = DeterministicWorkflow(trace)
    result = workflow.run("p3_external_validation_preparation", lambda: run_p3_external(data_root, output, trace=trace))
    manifest = {"run_id": utc_now(), "phase": "p3_external_validation_preparation", "data_root": str(data_root), "environment": environment(), "source_hashes": source_hashes(PROJECT_ROOT), "git_revision": git_revision(PROJECT_ROOT), "artifacts": {"results": str(output / "p3_external_readiness.json"), "checks": str(output / "p3_external_checks.csv"), "candidates": str(output / "p3_external_feature_candidates.csv"), "actions": str(output / "p3_external_actions.csv"), "report": str(output / "P3_EXTERNAL_READINESS.md"), "trace": str(output / "trace.jsonl")}}
    write_json(output / "run_manifest.json", manifest)
    print(f"P3-B preparation completed (audit only). Status: {result['gate']['status']}. Training: {result['training_performed']}. Report: {output / 'P3_EXTERNAL_READINESS.md'}")


def command_agentic_ablation(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "agentic_v2")
    trace = TraceRecorder(output / "trace.jsonl")
    client = configured_client() if getattr(args, "llm", False) else None
    result = run_synthetic_ablation(output, client, trace)
    write_agentic_report(output / "AGENTIC_V2_REPORT.md", result)
    write_json(output / "run_manifest.json", {"run_id": result["run_id"], "phase": result["phase"], "source_hashes": result["source_hashes"], "environment": result["environment"], "llm_enabled": result["llm_enabled"], "artifacts": {"results": str(output / "agentic_synthetic_results.json"), "summary": str(output / "agentic_synthetic_summary.csv"), "detail": str(output / "agentic_synthetic_detail.csv"), "report": str(output / "AGENTIC_V2_REPORT.md")}})
    print(json.dumps({"runs": len(result["rows"]), "llm_calls": len(result["llm_calls"]), "feedback": result["feedback"], "report": str(output / "AGENTIC_V2_REPORT.md")}, ensure_ascii=False, indent=2))


def command_agentic_real(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "agentic_v2")
    result = run_real_focused(data_root, output)
    print(json.dumps({"transfer_rows": len(result["transfer_rows"]), "missing_rows": len(result["missing_rows"]), "statistics": len(result["statistics"]), "elapsed_seconds": result["elapsed_seconds"], "results": str(output / "agentic_real_focused_results.json")}, ensure_ascii=False, indent=2))


def command_agentic_replay(args) -> None:
    data_root = _path(args.data_root, DEFAULT_DATA_ROOT)
    output = _path(args.output, PROJECT_ROOT / "reports" / "agentic_v2")
    trace = TraceRecorder(output / "replay_trace.jsonl")
    client = configured_client() if getattr(args, "llm", False) else None
    result = run_real_replay(data_root, output, client, trace)
    print(json.dumps({"runs": len(result["rows"]), "llm_calls": len(result["llm_calls"]), "actions": {action: sum(row["action"] == action for row in result["rows"]) for action in sorted({row["action"] for row in result["rows"]})}, "elapsed_seconds": result["elapsed_seconds"], "results": str(output / "agentic_real_replay_results.json")}, ensure_ascii=False, indent=2))


def command_agentic_e1(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "agentic_v2" / "e1")
    result = run_e1(output)
    write_json(output / "run_manifest.json", {"run_id": utc_now(), "phase": "agentic_v2_e1_reference", "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "artifacts": {"results": str(output / "e1_results.json"), "summary": str(output / "e1_summary.csv")}})
    print(json.dumps({"tasks": len(result["tasks"]), "summary": result["summary"], "results": str(output / "e1_results.json")}, ensure_ascii=False, indent=2))


def command_agentic_report(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "agentic_v2")
    def read(path):
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    synthetic = read(output / "agentic_synthetic_results.json")
    if synthetic is None:
        raise RuntimeError("Run agentic-ablation before generating the consolidated report")
    focused = read(output / "agentic_real_focused_results.json")
    replay = read(output / "agentic_real_replay_results.json")
    e1 = read(output / "e1" / "e1_results.json")
    e6 = read(output / "e6_reference" / "e6_results.json")
    historical = read(PROJECT_ROOT / "reports" / "phase6" / "e6_results.json")
    write_agentic_report(output / "AGENTIC_V2_REPORT.md", synthetic, focused, replay, e1, e6, historical)
    print(json.dumps({"report": str(output / "AGENTIC_V2_REPORT.md"), "synthetic": bool(synthetic), "focused": bool(focused), "replay": bool(replay), "e1": bool(e1), "e6_reference": bool(e6)}, ensure_ascii=False, indent=2))


def command_agentic_evaluate(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "performance_audit")
    from .agentic.visualization import render
    data = collect(PROJECT_ROOT, data_root=_path(args.data_root, DEFAULT_DATA_ROOT) if args.data_root else None)
    summary = write_performance(PROJECT_ROOT, output, data)
    figures = render(data, output / "figures")
    write_performance_report(output, data, figures)
    write_tables(output, data)
    print(json.dumps({"report": str(output / "PERFORMANCE_REPORT.md"), "gallery": str(output / "figures" / "FIGURE_GALLERY.html"), "figures": len(figures), "metric_rows": summary["metric_rows"], "sample_rows": summary["sample_rows"], "checks": summary["checks"]}, ensure_ascii=False, indent=2))


def command_discovery(args) -> None:
    from .discovery.experiments import run_suite
    from .discovery.report import write_report
    output = _path(args.output, PROJECT_ROOT / "reports" / "upgrade_2_0")
    client = configured_client() if args.llm else None
    result = run_suite(_path(args.data_root, DEFAULT_DATA_ROOT), output, suite=args.suite, backend=args.backend, llm_client=client, dev_only=args.dev_only)
    report = write_report(output, result)
    print(json.dumps({"report": str(report), "suite": args.suite, "backend": args.backend, "dev_only": args.dev_only, "real_lags": [row["release_lag_minutes"] for row in result["real"]["rows"]] if result.get("real") else [], "synthetic": bool(result.get("synthetic"))}, ensure_ascii=False, indent=2))


def command_discovery_matrix(args) -> None:
    from .discovery.matrix import run_matrix
    output = _path(args.output, PROJECT_ROOT / "reports" / "upgrade_2_0" / "full_matrix")
    result = run_matrix(_path(args.data_root, DEFAULT_DATA_ROOT), output, suite=args.suite, backend=args.backend)
    print(json.dumps({"report": str(output / "FULL_MATRIX_REPORT.md"), "suite": args.suite, "backend": args.backend, "outer_final_test_accessed": result["manifest"]["outer_final_test_accessed"], "real_folds": len(result["real"]["rows"]) if result.get("real") else 0, "synthetic": bool(result.get("synthetic")), "architecture": bool(result.get("architecture")), "elapsed_seconds": result["manifest"]["elapsed_seconds"]}, ensure_ascii=False, indent=2))


def command_discovery_feedback(args) -> None:
    from .discovery.evolution import run_evolution
    from .discovery.evolution_report import write_evolution_report
    output = _path(args.output, PROJECT_ROOT / "reports" / "upgrade_2_0" / "evolution")
    result = run_evolution(_path(args.data_root, DEFAULT_DATA_ROOT), output, suite=args.suite, backend=args.backend)
    report = write_evolution_report(output, result)
    print(json.dumps({"report": str(report), "suite": args.suite, "backend": args.backend, "outer_final_test_accessed": result["manifest"]["outer_final_test_accessed"], "real_folds": len(result["real"]["rows"]) if result.get("real") else 0, "synthetic_feedback_rows": len(result["synthetic"]["feedback"]["rows"]) if result.get("synthetic") else 0, "elapsed_seconds": result["manifest"]["elapsed_seconds"]}, ensure_ascii=False, indent=2))


def command_discovery_confirmation(args) -> None:
    from .discovery.confirmation import parse_seeds, run_confirmation
    from .discovery.confirmation_report import write_confirmation_report
    reference = _path(args.reference, PROJECT_ROOT / "reports" / "upgrade_2_0" / "evolution")
    output = _path(args.output, reference / "confirmation")
    result = run_confirmation(reference=reference, output=output, seeds=parse_seeds(args.seeds), backend=args.backend)
    report = write_confirmation_report(output, result)
    print(json.dumps({"report": str(report), "seeds": result["manifest"]["seeds"], "feedback_rows": len(result["feedback"]["rows"]), "runtime_rows": len(result["runtime"]["rows"]), "real_data_accessed": result["manifest"]["real_data_accessed"], "outer_final_test_accessed": result["manifest"]["outer_final_test_accessed"], "elapsed_seconds": result["manifest"]["elapsed_seconds"]}, ensure_ascii=False, indent=2))


def command_status(args) -> None:
    path = PROJECT_ROOT / "PROJECT_STATUS.md"
    print(path.read_text(encoding="utf-8") if path.exists() else "No project status file found.")


def _llm_error(exc: LLMError, output: Path | None = None) -> None:
    result = {"status": "error", "error_code": exc.code, "error": str(exc), "error_details": exc.details}
    if output is not None:
        write_json(output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1)


def command_llm_status(args) -> None:
    try:
        cfg = LLMConfig.from_environment()
    except LLMError as exc:
        _llm_error(exc)
    print(json.dumps({"configured": bool(cfg.api_key), "network_probe": False, **cfg.metadata()}, ensure_ascii=False, indent=2))


def command_llm_probe(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "llm")
    try:
        result = configured_client().probe()
    except LLMError as exc:
        _llm_error(exc, output / "probe.json")
    write_json(output / "probe.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def command_llm_benchmark(args) -> None:
    output = _path(args.output, PROJECT_ROOT / "reports" / "llm")
    try:
        client = configured_client()
        probe = None if args.skip_probe else client.probe()
    except LLMError as exc:
        _llm_error(exc, output / "operator_benchmark.json")
    if probe is not None:
        write_json(output / "probe.json", probe)
    deterministic, llm = run_operator_benchmark(Registry(), client)
    summary = llm["summary"]
    benchmark_config = load_yaml("phase4_operators.yaml")
    contract = {"benchmark_tools": benchmark_config.get("benchmark_tools", []), "task_ids": [task["task_id"] for task in benchmark_config["tasks"]], "expected_operators_sent": False, "industrial_data_sent": False, "selection_policy_hints_sent": any(bool(task.get("policy_hint")) for task in benchmark_config["tasks"]), "primary_operator_only": True, "local_dependency_expansion": True}
    result = {"run_id": utc_now(), "scope": "synthetic_operator_selection_only; no industrial data rows sent", "probe": probe, "prompt_contract": contract, "deterministic": deterministic, "llm": llm, "config": client.config.metadata(), "source_hashes": source_hashes(PROJECT_ROOT)}
    write_json(output / "operator_benchmark.json", result)
    write_llm_benchmark_report(output / "LLM_BENCHMARK.md", result)
    print(json.dumps({"status": "completed" if summary["errors"] == 0 and summary["invalid_selections"] == 0 else "partial", "summary": summary, "report": str(output / "LLM_BENCHMARK.md")}, ensure_ascii=False, indent=2))
    if summary["errors"] or summary["invalid_selections"]:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Agentic Soft Sensing research framework")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, function in (("audit", command_audit), ("registry", command_registry), ("baseline", command_baseline), ("phase1", command_phase1), ("phase2", command_phase2), ("phase3", command_phase3), ("phase4", command_phase4), ("phase5", command_phase5), ("phase6", command_phase6), ("p3", command_p3), ("p3-real", command_p3_real), ("p3-external", command_p3_external)):
        p = sub.add_parser(name)
        p.add_argument("--data-root", default=None)
        p.add_argument("--output", default=None)
        if name in ("baseline", "phase1"):
            p.add_argument("--artifacts", default=None)
            p.add_argument("--seed", type=int, default=42)
        if name == "baseline":
            p.add_argument("--release-lags", default=None, help="Comma-separated lags, e.g. 0,120")
            p.add_argument("--models", default=None, help="Comma-separated model IDs")
        if name in ("phase4", "phase6"):
            p.add_argument("--llm", action="store_true", help="Opt in to literal LLM operator comparison; sends only synthetic operator tasks")
        p.set_defaults(function=function)
    p = sub.add_parser("agentic-ablation", help="Run v2 synthetic agentic ablation and feedback optimization")
    p.add_argument("--output", default=None)
    p.add_argument("--llm", action="store_true", help="Opt in to sending only allowlisted synthetic state to the configured LLM")
    p.set_defaults(function=command_agentic_ablation)
    p = sub.add_parser("agentic-real", help="Run v2 Mendeley transfer/missing focused ablation")
    p.add_argument("--data-root", default=None)
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_agentic_real)
    p = sub.add_parser("agentic-replay", help="Replay Mendeley through AgenticWorkflow v2")
    p.add_argument("--data-root", default=None)
    p.add_argument("--output", default=None)
    p.add_argument("--llm", action="store_true", help="Opt in to sending only a generic real-task template; no industrial observations")
    p.set_defaults(function=command_agentic_replay)
    p = sub.add_parser("agentic-report", help="Consolidate available v2 evidence into a Chinese report")
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_agentic_report)
    p = sub.add_parser("agentic-evaluate", help="Offline E1-E6/v2 performance audit and SCI-style figure generation")
    p.add_argument("--output", default=None)
    p.add_argument("--data-root", default=None, help="Used only if historical E2 predictions must be reconstructed")
    p.set_defaults(function=command_agentic_evaluate)
    p = sub.add_parser("agentic-e1", help="Run the original E1 retrieval reference without overwriting historical reports")
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_agentic_e1)
    p = sub.add_parser("llm-status", help="Show safe LLM configuration status without a network request")
    p.set_defaults(function=command_llm_status)
    p = sub.add_parser("llm-probe", help="Send one generic connectivity prompt; no industrial data")
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_llm_probe)
    p = sub.add_parser("llm-benchmark", help="Run literal LLM vs deterministic operator baselines on synthetic tasks")
    p.add_argument("--output", default=None)
    p.add_argument("--skip-probe", action="store_true", help="Skip the initial generic connectivity probe")
    p.set_defaults(function=command_llm_benchmark)
    p = sub.add_parser("discovery", aliases=["upgrade20"], help="Run Agentic Soft Sensing 2.0 discovery and controlled experiments")
    p.add_argument("--suite", choices=("all", "real", "synthetic"), default="all")
    p.add_argument("--backend", choices=("auto", "local", "langgraph"), default="auto")
    p.add_argument("--data-root", default=None)
    p.add_argument("--output", default=None)
    p.add_argument("--dev-only", action="store_true", help="Skip real final-test evaluation; selection remains validation-only")
    p.add_argument("--llm", action="store_true", help="Opt in to sanitized aggregate hypothesis proposals; no industrial rows or labels")
    p.set_defaults(function=command_discovery)
    p = sub.add_parser("discovery-matrix", aliases=["upgrade20-matrix"], help="Run the complete 2.0 comparison/ablation matrix without reopening the original outer test")
    p.add_argument("--suite", choices=("all", "real", "synthetic", "architecture"), default="all")
    p.add_argument("--backend", choices=("auto", "local", "langgraph"), default="auto")
    p.add_argument("--data-root", default=None)
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_discovery_matrix)
    p = sub.add_parser("discovery-feedback", aliases=["upgrade21"], help="Run 2.1 residual-feedback, knowledge, and shadow-first admission experiments")
    p.add_argument("--suite", choices=("all", "real", "synthetic"), default="all")
    p.add_argument("--backend", choices=("auto", "local", "langgraph"), default="auto")
    p.add_argument("--data-root", default=None)
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_discovery_feedback)
    p = sub.add_parser("discovery-confirmation", aliases=["upgrade21-confirmation"], help="Confirm the frozen 2.1 policy on disjoint synthetic seeds without real or outer data")
    p.add_argument("--seeds", default="201,202,203,204,205")
    p.add_argument("--backend", choices=("auto", "local", "langgraph"), default="auto")
    p.add_argument("--reference", default=None)
    p.add_argument("--output", default=None)
    p.set_defaults(function=command_discovery_confirmation)
    p = sub.add_parser("status")
    p.set_defaults(function=command_status)
    args = parser.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
