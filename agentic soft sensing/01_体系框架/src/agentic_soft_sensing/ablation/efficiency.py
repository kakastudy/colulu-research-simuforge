import os
import time
from contextlib import contextmanager
from typing import Any


def _rss_mb() -> float | None:
    try:
        import psutil
        return float(psutil.Process().memory_info().rss / 1024 / 1024)
    except (ImportError, OSError):
        try:
            with open("/proc/self/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        return float(line.split()[1]) / 1024
        except OSError:
            pass
    return None


def _peak_rss_mb() -> float | None:
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return float(value / (1024 * 1024 if os.uname().sysname == "Darwin" else 1024))
    except (ImportError, AttributeError, OSError):
        return None


@contextmanager
def measure():
    wall = time.perf_counter(); cpu = time.process_time(); before = _rss_mb()
    record: dict[str, Any] = {}
    try:
        yield record
    finally:
        elapsed = time.perf_counter() - wall
        cpu_elapsed = time.process_time() - cpu
        record.update({"wall_seconds": elapsed, "cpu_seconds": cpu_elapsed, "cpu_utilization_ratio": cpu_elapsed / elapsed if elapsed else None, "rss_before_mb": before, "rss_after_mb": _rss_mb(), "peak_rss_mb": _peak_rss_mb(), "peak_rss_scope": "process_cumulative_not_component_increment"})
