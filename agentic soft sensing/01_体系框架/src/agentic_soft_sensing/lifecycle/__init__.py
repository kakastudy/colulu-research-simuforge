"""Lifecycle primitives: admission, process sandbox, versioning and rollback."""

from .admission import AdmissionEvidence, AdmissionGate
from .gate import OutputGate
from .manager import LifecycleManager
from .sandbox import Sandbox, SandboxResult

__all__ = ["AdmissionEvidence", "AdmissionGate", "LifecycleManager", "OutputGate", "Sandbox", "SandboxResult"]
