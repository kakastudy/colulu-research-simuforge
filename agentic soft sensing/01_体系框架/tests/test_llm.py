import json
from pathlib import Path
from urllib import error

import pytest

from agentic_soft_sensing.ablation.operators import operator_benchmark
from agentic_soft_sensing.intelligence.llm import LLMClient, LLMConfig, LLMError, OptionalLLMPlanner, _NoRedirect
from agentic_soft_sensing.intelligence.operators import literal_operator_selection
from agentic_soft_sensing.registry import Registry


class _Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.payload


class _Opener:
    def __init__(self, payload):
        self.payload = payload
        self.request = None

    def open(self, request, timeout):
        self.request = request
        return _Response(self.payload)


def _config(key="test-secret"):
    return LLMConfig("https://example.test/v1", "test-model", key, 5, 128, 0, "test")


def test_client_payload_and_metadata_never_expose_key():
    opener = _Opener({"model": "test-model", "choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3}})
    client = LLMClient(_config(), opener)
    assert client.complete("Reply with OK only.") == "OK"
    assert opener.request.full_url == "https://example.test/v1/chat/completions"
    assert opener.request.get_header("Authorization") == "Bearer test-secret"
    assert json.loads(opener.request.data)["model"] == "test-model"
    assert "test-secret" not in repr(client.config)
    assert "test-secret" not in json.dumps(client.metadata())
    assert client.last_usage["total_tokens"] == 3


def test_empty_reasoning_response_records_safe_diagnostics_and_clears_stale_usage():
    opener = _Opener({"model": "test-model", "choices": [{"message": {"content": "OK"}}], "usage": {"total_tokens": 3}})
    client = LLMClient(_config(), opener)
    assert client.complete("task") == "OK"
    opener.payload = {"model": "test-model", "choices": [{"finish_reason": "length", "message": {"content": None, "reasoning_content": "private reasoning"}}], "usage": {"completion_tokens": 128, "total_tokens": 130}}
    with pytest.raises(LLMError) as exc:
        client.complete("task")
    assert exc.value.code == "empty_response"
    assert exc.value.details == {"finish_reason": "length", "has_reasoning_content": True, "usage": {"completion_tokens": 128, "total_tokens": 130}}
    assert "private reasoning" not in str(exc.value) and "private reasoning" not in json.dumps(exc.value.details)
    opener.payload = {"model": "test-model", "choices": [{"message": {"content": "OK"}}]}
    assert client.complete("task") == "OK" and client.last_usage is None


def test_transient_rate_limit_retries_and_reports_attempts(monkeypatch):
    waits = []
    monkeypatch.setattr("agentic_soft_sensing.intelligence.llm.time.sleep", waits.append)
    class RetryOpener:
        def __init__(self):
            self.calls = 0
        def open(self, request, timeout):
            self.calls += 1
            if self.calls == 1:
                raise error.HTTPError(request.full_url, 429, "rate limit", {"Retry-After": "3"}, None)
            return _Response({"model": "test-model", "choices": [{"message": {"content": "OK"}}]})
    opener = RetryOpener()
    client = LLMClient(_config(), opener)
    assert client.complete("task") == "OK"
    assert opener.calls == 2 and waits == [3.0]
    assert client.last_attempts == 2 and client.last_retry_waits == [3.0]


def test_authentication_failure_is_not_retried():
    class FailureOpener:
        def __init__(self):
            self.calls = 0
        def open(self, request, timeout):
            self.calls += 1
            raise error.HTTPError(request.full_url, 401, "unauthorized", {}, None)
    opener = FailureOpener()
    client = LLMClient(_config(), opener)
    with pytest.raises(LLMError) as exc:
        client.complete("task")
    assert exc.value.code == "http_401" and opener.calls == 1
    assert exc.value.details["attempts"] == 1


def test_http_credentials_are_rejected_except_localhost():
    with pytest.raises(LLMError) as exc:
        LLMClient(LLMConfig("http://example.test/v1", "test-model", "test-secret"))
    assert exc.value.code == "insecure_base_url"
    assert LLMClient(LLMConfig("http://127.0.0.1/v1", "test-model", "test-secret"))
    assert _NoRedirect().redirect_request(None, None, 302, None, None, "https://other.test") is None


def test_credential_file_is_optional_and_key_is_not_in_metadata(tmp_path, monkeypatch):
    path = tmp_path / "llm.env"
    path.write_text("LLM_API_KEY=test-file-secret\n")
    monkeypatch.setenv("LLM_CREDENTIAL_FILE", str(path))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = LLMConfig.from_environment()
    assert cfg.api_key == "test-file-secret"
    assert cfg.credential_source == "credential_file"
    assert "test-file-secret" not in json.dumps(cfg.metadata())


def test_planner_is_opt_in_and_rejects_unknown_selection():
    assert OptionalLLMPlanner().status()["status"] == "not_configured"
    assert OptionalLLMPlanner().plan("task", ["op.knn_imputation"])["status"] == "not_configured"
    planner = OptionalLLMPlanner(lambda prompt: "op.knn_imputation")
    result = planner.plan("task", ["op.knn_imputation", "op.median_imputation"])
    assert result["selected"] == "op.knn_imputation" and result["format_exact"]
    invalid = OptionalLLMPlanner(lambda prompt: "op.unknown").plan("task", ["op.knn_imputation"])
    assert invalid["status"] == "invalid_selection" and invalid["selected"] is None


def test_literal_prompt_uses_primary_operator_and_excludes_expected_from_context():
    prompts = []
    def capture(prompt):
        prompts.append(prompt)
        return "op.knn_imputation"
    registry = Registry()
    task = {"task_id": "test", "description": "Select KNN imputation", "state": {"requires_verification": True}, "expected": ["op.standard_scaling", "op.knn_imputation", "op.output_validation"]}
    literal_operator_selection(task, registry, capture)
    assert "primary operator" in prompts[0] and "expanded locally" in prompts[0]
    assert "expected" not in prompts[0] and "op.mice_imputation" not in prompts[0]


def test_literal_operator_benchmark_executes_only_registered_plans():
    registry = Registry()
    task = {"task_id": "test", "description": "Select KNN imputation", "state": {"requires_verification": True}, "expected": ["op.standard_scaling", "op.knn_imputation", "op.output_validation"]}
    row = literal_operator_selection(task, registry, lambda prompt: "op.knn_imputation")
    assert row["plan"] == task["expected"] and row["plan_correct"]
    rows, llm = operator_benchmark(registry, lambda prompt: "op.knn_imputation")
    assert len(rows) == 24 and len(llm["literal_comparison"]) == 8
    assert llm["summary"]["completed"] == 8
    assert all(row["status"] == "completed" for row in llm["literal_comparison"])
    assert all(row["execution_success"] for row in llm["literal_comparison"])


def test_client_errors_are_sanitized():
    def fail(prompt):
        raise RuntimeError("sensitive response body")
    result = OptionalLLMPlanner(fail).plan("task", ["op.knn_imputation"])
    assert result["status"] == "error" and result["error_code"] == "client_error"
    assert "sensitive" not in result["error"]
