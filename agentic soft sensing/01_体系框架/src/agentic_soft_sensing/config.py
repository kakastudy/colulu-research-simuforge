from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = PROJECT_ROOT.parent
DEFAULT_DATA_ROOT = WORKSPACE_ROOT / "data"
CONFIG_DIR = PROJECT_ROOT / "configs"


def load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Configuration must be a mapping: {path}")
    return data


def project_config() -> dict[str, Any]:
    return load_yaml("project.yaml")


def dataset_config() -> dict[str, Any]:
    return load_yaml("datasets.yaml")["datasets"]
