from dataclasses import asdict
from typing import Any

import numpy as np

from ..contracts import GateDecision


class OutputGate:
    """Deterministic Phase 1 output validation; not a deployment approval system."""

    @staticmethod
    def validate(predictions: np.ndarray, expected_rows: int, physical_bounds: tuple[float, float] | None = None) -> GateDecision:
        reasons: list[str] = []
        arr = np.asarray(predictions).reshape(-1)
        if len(arr) != expected_rows:
            reasons.append(f"wrong prediction length: {len(arr)} != {expected_rows}")
        if not np.isfinite(arr).all():
            reasons.append("prediction contains non-finite values")
        if physical_bounds is not None and np.isfinite(arr).any():
            low, high = physical_bounds
            if ((arr < low) | (arr > high)).any():
                reasons.append("prediction outside physical range")
        return GateDecision(accepted=not reasons, reasons=tuple(reasons), action="accept_output" if not reasons else "reject_output")

    @staticmethod
    def to_dict(decision: GateDecision) -> dict[str, Any]:
        return asdict(decision)
