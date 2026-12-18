"""Runtime evidence for independent admission; process RSS is not candidate-only memory."""

import sys
import time
from typing import Any, Callable

import numpy as np


def process_rss_mb() -> float | None:
    try:
        import resource
        value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return value / (1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0)
    except (ImportError, OSError, ValueError):
        return None


def measure_inference(fn: Callable[[], Any], rows: int, warmup_repeats: int = 1, measurement_repeats: int = 3) -> dict[str, Any]:
    if rows <= 0 or warmup_repeats < 0 or measurement_repeats < 1:
        raise ValueError("Runtime measurement requires positive rows/repeats and nonnegative warmups")
    for _ in range(warmup_repeats):
        fn()
    wall = []; cpu = []
    for _ in range(measurement_repeats):
        wall_start = time.perf_counter(); cpu_start = time.process_time()
        fn()
        wall.append((time.perf_counter() - wall_start) * 1000 / rows)
        cpu.append((time.process_time() - cpu_start) * 1000 / rows)
    return {"candidate_inference_ms_per_row": float(np.percentile(wall, 95)), "candidate_cpu_ms_per_row": float(np.percentile(cpu, 95)), "process_rss_mb": process_rss_mb(), "warmup_repeats": int(warmup_repeats), "measurement_repeats": int(measurement_repeats), "sample_rows": int(rows), "percentile": 95, "scope": "cached E3 plan and candidate inference; excludes fitting, cold E3 imputation and LLM; RSS is process peak, not candidate-only"}
