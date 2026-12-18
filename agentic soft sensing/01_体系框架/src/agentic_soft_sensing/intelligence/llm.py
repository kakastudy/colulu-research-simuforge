import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable
from urllib import error, parse, request

from ..config import load_yaml


DEFAULT_CREDENTIAL_FILE = Path.home() / ".cache" / "agentic_soft_sensing" / "llm.env"


class LLMError(RuntimeError):
    """Safe-to-report LLM error; messages never include credentials or response bodies."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)
    timeout_seconds: float = 90.0
    max_tokens: int = 4096
    temperature: float = 0.0
    credential_source: str = "none"
    max_retries: int = 2
    retry_backoff_seconds: float = 2.0
    max_retry_wait_seconds: float = 60.0

    @classmethod
    def from_environment(cls) -> "LLMConfig":
        cfg = load_yaml("llm.yaml")["llm"]
        base_url = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL") or cfg["base_url"]
        model = os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or cfg["model"]
        api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        source = "LLM_API_KEY" if os.getenv("LLM_API_KEY") else ("OPENAI_API_KEY" if os.getenv("OPENAI_API_KEY") else "none")
        if not api_key:
            path = Path(os.getenv("LLM_CREDENTIAL_FILE") or cfg.get("credential_file") or str(DEFAULT_CREDENTIAL_FILE)).expanduser()
            api_key = _read_credential(path)
            if api_key:
                source = "credential_file"
        try:
            timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", cfg["timeout_seconds"]))
            max_tokens = int(os.getenv("LLM_MAX_TOKENS", cfg["max_tokens"]))
            temperature = float(os.getenv("LLM_TEMPERATURE", cfg["temperature"]))
            max_retries = int(os.getenv("LLM_MAX_RETRIES", cfg.get("max_retries", 2)))
            backoff = float(os.getenv("LLM_RETRY_BACKOFF_SECONDS", cfg.get("retry_backoff_seconds", 2)))
            max_wait = float(os.getenv("LLM_MAX_RETRY_WAIT_SECONDS", cfg.get("max_retry_wait_seconds", 60)))
        except (TypeError, ValueError):
            raise LLMError("invalid_configuration", "LLM timeout, token limit, temperature or retry settings are invalid") from None
        if not math.isfinite(timeout) or not math.isfinite(temperature) or not math.isfinite(backoff) or not math.isfinite(max_wait) or timeout <= 0 or max_tokens <= 0 or not 0 <= temperature <= 2 or not 0 <= max_retries <= 5 or backoff < 0 or max_wait < 0:
            raise LLMError("invalid_configuration", "LLM timeout, token limit, temperature or retry settings are outside their allowed range")
        return cls(str(base_url).rstrip("/"), str(model), api_key, timeout, max_tokens, temperature, source, max_retries, backoff, max_wait)

    def metadata(self) -> dict[str, Any]:
        return {"provider": "openai_compatible", "base_url": self.base_url, "model": self.model, "timeout_seconds": self.timeout_seconds, "max_tokens": self.max_tokens, "temperature": self.temperature, "credential_source": self.credential_source, "max_retries": self.max_retries, "retry_backoff_seconds": self.retry_backoff_seconds, "max_retry_wait_seconds": self.max_retry_wait_seconds}


def _read_credential(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        raise LLMError("credential_file_unreadable", "The local LLM credential file is not readable") from None
    for line in text.splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        if "=" in value:
            name, value = value.split("=", 1)
            if name.strip() not in ("LLM_API_KEY", "OPENAI_API_KEY", "API_KEY"):
                continue
        elif not value.startswith("sk-"):
            continue
        value = value.strip().strip("\"").strip("'")
        if value:
            return value
    return None


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _retry_after(headers) -> float | None:
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if not isinstance(raw, str):
        return None
    try:
        value = float(raw)
        return value if math.isfinite(value) and value >= 0 else None
    except ValueError:
        pass
    try:
        date = parsedate_to_datetime(raw)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


class LLMClient:
    """Minimal OpenAI-compatible chat client using only the Python standard library."""

    def __init__(self, config: LLMConfig, opener=None):
        self.config = config
        parsed = parse.urlsplit(config.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise LLMError("invalid_base_url", "LLM base URL must be an HTTP(S) endpoint without credentials, query or fragment")
        if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise LLMError("insecure_base_url", "LLM credentials require HTTPS except for localhost")
        if not config.model or not config.api_key:
            raise LLMError("missing_configuration", "LLM model and API key are required")
        if not 0 <= config.max_retries <= 5 or not math.isfinite(config.retry_backoff_seconds) or not math.isfinite(config.max_retry_wait_seconds) or config.retry_backoff_seconds < 0 or config.max_retry_wait_seconds < 0:
            raise LLMError("invalid_configuration", "LLM retry settings are invalid")
        self.endpoint = config.base_url if config.base_url.endswith("/chat/completions") else config.base_url + "/chat/completions"
        self.opener = opener or request.build_opener(_NoRedirect())
        self.last_usage: dict[str, int] | None = None
        self.last_response_model: str | None = None
        self.last_latency_seconds: float | None = None
        self.last_attempts = 0
        self.last_retry_waits: list[float] = []

    def redact(self, text: str) -> str:
        return text.replace(self.config.api_key, "[REDACTED]") if self.config.api_key else text

    def metadata(self) -> dict[str, Any]:
        return {**self.config.metadata(), "last_response_model": self.last_response_model, "last_usage": self.last_usage, "last_attempts": self.last_attempts, "last_retry_wait_seconds": self.last_retry_waits}

    def complete(self, prompt: str, max_tokens: int | None = None) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMError("empty_prompt", "LLM prompt must not be empty")
        body = {"model": self.config.model, "messages": [{"role": "system", "content": "Follow the user's output format exactly. Do not claim to execute tools or approve deployment."}, {"role": "user", "content": prompt}], "temperature": self.config.temperature, "max_tokens": max_tokens or self.config.max_tokens, "stream": False}
        req = request.Request(self.endpoint, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json", "Accept": "application/json"}, method="POST")
        self.last_usage = None
        self.last_response_model = None
        self.last_latency_seconds = None
        self.last_attempts = 0
        self.last_retry_waits = []
        start = time.perf_counter()
        for attempt in range(self.config.max_retries + 1):
            self.last_attempts = attempt + 1
            try:
                with self.opener.open(req, timeout=self.config.timeout_seconds) as response:
                    raw = response.read(1_000_001)
                break
            except error.HTTPError as exc:
                retry_after = _retry_after(exc.headers)
                details = {"http_status": exc.code, "attempts": self.last_attempts, "retry_wait_seconds": list(self.last_retry_waits)}
                if retry_after is not None:
                    details["retry_after_seconds"] = retry_after
                can_retry = exc.code in (429, 500, 502, 503, 504) and attempt < self.config.max_retries
                wait = retry_after if retry_after is not None else self.config.retry_backoff_seconds * (2 ** attempt)
                if can_retry and wait <= self.config.max_retry_wait_seconds:
                    self.last_retry_waits.append(wait)
                    if wait:
                        time.sleep(wait)
                    continue
                self.last_latency_seconds = time.perf_counter() - start
                raise LLMError(f"http_{exc.code}", f"LLM endpoint returned HTTP {exc.code}", details) from None
            except (TimeoutError, error.URLError) as exc:
                self.last_latency_seconds = time.perf_counter() - start
                if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                    raise LLMError("timeout", "LLM endpoint timed out", {"attempts": self.last_attempts}) from None
                raise LLMError("network_error", "Could not reach the LLM endpoint", {"attempts": self.last_attempts}) from None
            except OSError:
                self.last_latency_seconds = time.perf_counter() - start
                raise LLMError("network_error", "Could not reach the LLM endpoint", {"attempts": self.last_attempts}) from None
        self.last_latency_seconds = time.perf_counter() - start
        if len(raw) > 1_000_000:
            raise LLMError("response_too_large", "LLM response exceeded the safety limit")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise LLMError("invalid_response", "LLM endpoint returned invalid JSON") from None
        if not isinstance(payload, dict):
            raise LLMError("invalid_response", "LLM endpoint returned an invalid response shape")
        if isinstance(payload.get("error"), dict):
            raise LLMError("provider_error", "LLM provider returned an error")
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise LLMError("invalid_response", "LLM endpoint returned no chat choices")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise LLMError("invalid_response", "LLM endpoint returned no assistant message")
        usage = payload.get("usage")
        self.last_usage = {key: int(usage[key]) for key in ("prompt_tokens", "completion_tokens", "total_tokens") if isinstance(usage, dict) and isinstance(usage.get(key), (int, float)) and not isinstance(usage[key], bool)} if isinstance(usage, dict) else None
        model = payload.get("model")
        self.last_response_model = self.redact(str(model)[:128]) if isinstance(model, str) else None
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))
        if not isinstance(content, str) or not content.strip():
            raw_reason = choices[0].get("finish_reason")
            safe_reason = raw_reason if raw_reason in ("stop", "length", "tool_calls", "content_filter", "function_call") else ("other" if raw_reason is not None else None)
            details = {"finish_reason": safe_reason, "has_reasoning_content": bool(message.get("reasoning_content")), "usage": self.last_usage}
            raise LLMError("empty_response", "LLM endpoint returned an empty assistant response", details)
        return self.redact(content.strip())

    def __call__(self, prompt: str) -> str:
        return self.complete(prompt)

    def probe(self) -> dict[str, Any]:
        start = time.perf_counter()
        text = self.complete("Reply with OK only.", max_tokens=64)
        return {"status": "connected", "probe_expected_response": text.strip().upper().rstrip(".") == "OK", "response": text[:200], "elapsed_seconds": time.perf_counter() - start, **self.metadata()}


def configured_client() -> LLMClient:
    config = LLMConfig.from_environment()
    if not config.api_key:
        raise LLMError("missing_api_key", "LLM API key is missing; set LLM_API_KEY or use the local credential file")
    return LLMClient(config)


def _selection(response: str, candidates: list[str]) -> tuple[str | None, bool]:
    text = response.strip()
    if text in candidates:
        return text, True
    cleaned = text.strip("` ").strip('"\'')
    if cleaned in candidates:
        return cleaned, False
    try:
        value = json.loads(cleaned)
        if isinstance(value, dict):
            for key in ("operator_id", "candidate_id", "selected"):
                if value.get(key) in candidates:
                    return value[key], False
    except (json.JSONDecodeError, TypeError):
        pass
    matches = [item for item in candidates if re.search(r"(?<![A-Za-z0-9_])" + re.escape(item) + r"(?![A-Za-z0-9_])", text)]
    return (matches[0], False) if len(matches) == 1 else (None, False)


class OptionalLLMPlanner:
    """Optional injected LLM; no network call is made unless a client is explicitly supplied."""

    def __init__(self, client: Callable[[str], str] | None = None):
        self.client = client

    def status(self) -> dict[str, Any]:
        if self.client is None:
            return {"available": False, "status": "not_configured", "note": "No LLM client was injected; deterministic planners are executed and no literal LLM comparison is claimed."}
        metadata = self.client.metadata() if hasattr(self.client, "metadata") else {}
        return {"available": True, "status": "configured", "note": "LLM client injected; status alone does not establish connectivity or scientific gain.", **metadata}

    def plan(self, task: str, candidates: list[str], context: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.client is None:
            return {"available": False, "status": "not_configured", "selected": None}
        prompt = f"Task: {task}\nCandidates: {', '.join(candidates)}\nSelect the primary operator for the task. Dependencies and explicitly required output verification are expanded locally; do not return a list. Return exactly one candidate ID from the list and nothing else."
        if context:
            prompt += "\nContext (JSON): " + json.dumps(context, ensure_ascii=False, sort_keys=True)
        start = time.perf_counter()
        try:
            response = self.client(prompt)
        except LLMError as exc:
            return {"available": True, "status": "error", "selected": None, "error_code": exc.code, "error": str(exc), "error_details": exc.details, "elapsed_seconds": time.perf_counter() - start, "attempts": getattr(self.client, "last_attempts", None), "retry_wait_seconds": getattr(self.client, "last_retry_waits", None), "usage": getattr(self.client, "last_usage", None), "response_model": getattr(self.client, "last_response_model", None)}
        except Exception:
            return {"available": True, "status": "error", "selected": None, "error_code": "client_error", "error": "The injected LLM client failed", "elapsed_seconds": time.perf_counter() - start}
        if not isinstance(response, str):
            return {"available": True, "status": "invalid_response", "selected": None, "elapsed_seconds": time.perf_counter() - start}
        if hasattr(self.client, "redact"):
            response = self.client.redact(response)
        selected, exact = _selection(response, candidates)
        usage = getattr(self.client, "last_usage", None)
        model = getattr(self.client, "last_response_model", None)
        return {"available": True, "status": "completed" if selected else "invalid_selection", "selected": selected, "format_exact": exact, "raw_response": response[:500], "elapsed_seconds": time.perf_counter() - start, "attempts": getattr(self.client, "last_attempts", None), "retry_wait_seconds": getattr(self.client, "last_retry_waits", None), "usage": usage, "response_model": model}
