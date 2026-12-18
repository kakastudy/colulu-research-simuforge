import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import openpyxl
import pandas as pd
import sklearn
import yaml


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=str) + "\n"


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stable_json(value), encoding="utf-8")


def environment() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
        "openpyxl": openpyxl.__version__,
        "PyYAML": yaml.__version__,
        "joblib": joblib.__version__,
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def source_hashes(project_root: Path) -> dict[str, str]:
    files = sorted((project_root / "src").rglob("*.py")) + sorted((project_root / "configs").glob("*.yaml"))
    return {str(path.relative_to(project_root)): sha256(path) for path in files}


def git_revision(project_root: Path) -> str | None:
    try:
        result = subprocess.run(["git", "-C", str(project_root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None
