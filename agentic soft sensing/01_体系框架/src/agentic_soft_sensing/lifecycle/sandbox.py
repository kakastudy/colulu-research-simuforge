import multiprocessing
import time
from dataclasses import dataclass
from typing import Any, Callable

from threadpoolctl import threadpool_limits


@dataclass
class SandboxResult:
    success: bool
    value: Any = None
    error: str | None = None
    elapsed_seconds: float = 0.0
    peak_memory_mb: float | None = None
    memory_limit_enforced: bool = False


def _worker(connection, function, args, kwargs, memory_limit_mb):
    enforced = False
    try:
        if memory_limit_mb:
            try:
                import resource
                limit = int(memory_limit_mb * 1024 * 1024)
                _, hard = resource.getrlimit(resource.RLIMIT_AS)
                if hard != resource.RLIM_INFINITY:
                    limit = min(limit, hard)
                resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
                enforced = True
            except (ImportError, ValueError, OSError) as exc:
                raise RuntimeError(f"sandbox_memory_limit_unavailable: {exc}") from exc
        with threadpool_limits(limits=1):
            value = function(*args, **kwargs)
        peak = None
        try:
            import resource
            peak = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
        except ImportError:
            pass
        connection.send((True, value, None, peak, enforced))
    except BaseException as exc:
        try:
            connection.send((False, None, f"{type(exc).__name__}: {exc}", None, enforced))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        connection.close()


class Sandbox:
    """Process-isolated execution with timeout; not a security boundary against malicious code."""

    def __init__(self, timeout_seconds: float = 10.0, memory_limit_mb: int | None = None):
        self.timeout_seconds = timeout_seconds
        self.memory_limit_mb = memory_limit_mb

    def run(self, function: Callable, *args, **kwargs) -> SandboxResult:
        start = time.perf_counter()
        methods = multiprocessing.get_all_start_methods()
        ctx = multiprocessing.get_context("fork" if "fork" in methods else "spawn")
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_worker, args=(child, function, args, kwargs, self.memory_limit_mb))
        process.daemon = True
        try:
            with threadpool_limits(limits=1):
                process.start()
        except Exception as exc:
            parent.close(); child.close()
            return SandboxResult(False, error=f"sandbox_start_failed: {exc}", elapsed_seconds=time.perf_counter() - start)
        child.close()
        if not parent.poll(self.timeout_seconds):
            if process.is_alive():
                process.terminate(); process.join(1)
                if process.is_alive():
                    process.kill(); process.join(1)
            parent.close()
            return SandboxResult(False, error="sandbox_timeout", elapsed_seconds=time.perf_counter() - start)
        try:
            success, value, error, peak, enforced = parent.recv()
        except (EOFError, OSError) as exc:
            process.join(1)
            parent.close()
            return SandboxResult(False, error=f"sandbox_no_result: {exc}", elapsed_seconds=time.perf_counter() - start)
        parent.close(); process.join(1)
        if process.is_alive():
            process.terminate(); process.join(1)
        return SandboxResult(success, value, error, time.perf_counter() - start, peak, enforced)


def _success_probe():
    return 42


def _failure_probe():
    raise ValueError("deliberate sandbox failure")


def _timeout_probe():
    time.sleep(2)
    return 42


def sandbox_stress_cases(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    sandbox = Sandbox(timeout_seconds=cfg["sandbox_timeout_seconds"], memory_limit_mb=cfg["sandbox_memory_mb"])
    good = sandbox.run(_success_probe)
    bad = sandbox.run(_failure_probe)
    timeout = Sandbox(timeout_seconds=.15, memory_limit_mb=cfg["sandbox_memory_mb"]).run(_timeout_probe)
    return [{"case": name, "success": result.success, "error": result.error, "elapsed_seconds": result.elapsed_seconds, "peak_memory_mb": result.peak_memory_mb, "memory_limit_enforced": result.memory_limit_enforced} for name, result in (("good", good), ("exception", bad), ("timeout", timeout))]
