"""Agentic Soft Sensing 2.0: initial-model discovery and safe capability evolution.

This package is deliberately separate from historical phase1–phase6, P3 and agentic_v2
reports. Deterministic roles are the default; LangGraph is an optional orchestration backend.
"""

from .contracts import Budget, CandidateSpec, CapabilityAsset, Hypothesis

__all__ = ["Budget", "CandidateSpec", "CapabilityAsset", "Hypothesis"]
