from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Scenario:
    mechanism: str
    ratio: float
    seed: int
    variant: str | None = None
    window_hours: int | None = None
    tier: str | None = None

    @property
    def id(self) -> str:
        parts = [self.mechanism, f"r{self.ratio:.2f}"]
        if self.variant:
            parts.append(self.variant)
        if self.window_hours:
            parts.append(f"w{self.window_hours}h")
        if self.tier:
            parts.append(self.tier)
        parts.append(f"s{self.seed}")
        return "_".join(parts)

    @property
    def specialist_key(self) -> str:
        if self.mechanism in ("structural", "importance"):
            return self.id.rsplit("_s", 1)[0]
        return self.id

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "mechanism": self.mechanism, "ratio": self.ratio, "seed": self.seed, "variant": self.variant, "window_hours": self.window_hours, "tier": self.tier, "specialist_key": self.specialist_key}


def process_groups(feature_names: list[str]) -> list[str]:
    return [name.removeprefix("latest__") for name in feature_names if name.startswith("latest__")]


def feature_indices(feature_names: list[str], groups: list[str]) -> list[int]:
    return [index for index, name in enumerate(feature_names) if name.startswith(("latest__", "mean6h__")) and name.split("__", 1)[1] in groups]


def group_count(ratio: float, n_groups: int) -> int:
    if not 0 <= ratio <= 1:
        raise ValueError("Missing ratio must be in [0,1]")
    return int(np.floor(n_groups * ratio + 0.5))


def scenarios(cfg: dict[str, Any]) -> list[Scenario]:
    result = []
    for ratio in cfg["missing_fractions"]:
        for seed in cfg["seeds"]:
            result.append(Scenario("mcar", ratio, seed))
            for hours in cfg["continuous_window_hours"]:
                result.append(Scenario("continuous", ratio, seed, window_hours=hours))
            for variant in cfg["structural_variants"]:
                result.append(Scenario("structural", ratio, seed, variant=variant))
            for tier in cfg["importance_tiers"]:
                result.append(Scenario("importance", ratio, seed, tier=tier))
            result.append(Scenario("joint", ratio, seed, window_hours=cfg["joint_window_hours"]))
    return result


def _rng(seed: int, split_code: int, salt: int = 0) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence([seed, split_code, salt]))


def _continuous_vector(times: pd.Series, hours: int, ratio: float, rng: np.random.Generator) -> np.ndarray:
    if len(times) == 0:
        return np.zeros(0, dtype=bool)
    if hours <= 0:
        raise ValueError("Window hours must be positive")
    times = pd.to_datetime(times).reset_index(drop=True)
    elapsed = (times - times.iloc[0]).dt.total_seconds().to_numpy() / 3600.0
    segment = np.floor(elapsed / hours).astype(int)
    segments = [np.flatnonzero(segment == value) for value in np.unique(segment)]
    target = group_count(ratio, len(times))
    if target == 0:
        return np.zeros(len(times), dtype=bool)
    order = rng.permutation(len(segments))
    mask = np.zeros(len(times), dtype=bool)
    remaining = target
    for index in order:
        block = segments[index]
        if remaining <= 0:
            break
        if len(block) <= remaining:
            mask[block] = True
            remaining -= len(block)
        else:
            start = int(rng.integers(0, len(block) - remaining + 1))
            mask[block[start:start + remaining]] = True
            remaining = 0
    if remaining:
        raise RuntimeError("Continuous mask could not reach requested target")
    return mask


def importance_selection(order: list[str], ratio: float, tier: str) -> list[str]:
    k = group_count(ratio, len(order))
    if tier == "high":
        return order[:k]
    if tier == "low":
        return order[-k:] if k else []
    if tier == "medium":
        start = (len(order) - k) // 2
        return order[start:start + k]
    raise ValueError(f"Unknown importance tier: {tier}")


def generate_mask(times: pd.Series, groups: list[str], scenario: Scenario, cfg: dict[str, Any], importance_order: list[str], split_code: int) -> np.ndarray:
    n = len(times)
    mask = np.zeros((n, len(groups)), dtype=bool)
    index = {group: i for i, group in enumerate(groups)}
    k = group_count(scenario.ratio, len(groups))
    if scenario.mechanism == "mcar":
        rng = _rng(scenario.seed, split_code, 101)
        mask = rng.random((n, len(groups))) < scenario.ratio
    elif scenario.mechanism == "continuous":
        if scenario.window_hours is None:
            raise ValueError("Continuous scenario requires window_hours")
        for gi in range(len(groups)):
            mask[:, gi] = _continuous_vector(times, scenario.window_hours, scenario.ratio, _rng(scenario.seed, split_code, 201 + gi))
    elif scenario.mechanism == "structural":
        if scenario.variant is None:
            raise ValueError("Structural scenario requires variant")
        chosen = cfg["structural_subsets"][f"{scenario.ratio:.2f}"][scenario.variant]
        if len(chosen) != k or len(set(chosen)) != k or any(group not in index for group in chosen):
            raise ValueError(f"Invalid structural subset for {scenario.id}: {chosen}")
        mask[:, [index[group] for group in chosen]] = True
    elif scenario.mechanism == "importance":
        if scenario.tier is None:
            raise ValueError("Importance scenario requires tier")
        chosen = importance_selection(importance_order, scenario.ratio, scenario.tier)
        mask[:, [index[group] for group in chosen]] = True
    elif scenario.mechanism == "joint":
        static_n = min(k // 2, len(cfg["joint_static_groups"]))
        cont_n = min(max(1, k // 3), len(cfg["joint_continuous_groups"]))
        static = cfg["joint_static_groups"][:static_n]
        continuous = cfg["joint_continuous_groups"][:cont_n]
        if set(static) & set(continuous):
            raise ValueError("Joint static and continuous groups must not overlap")
        for group in static:
            mask[:, index[group]] = True
        shared = _continuous_vector(times, scenario.window_hours or cfg["joint_window_hours"], scenario.ratio, _rng(scenario.seed, split_code, 301))
        for group in continuous:
            mask[:, index[group]] = shared
        remaining = [group for group in groups if group not in set(static + continuous)]
        probability = (scenario.ratio * len(groups) - static_n - cont_n * scenario.ratio) / len(remaining)
        probability = float(np.clip(probability, 0, 1))
        rng = _rng(scenario.seed, split_code, 302)
        for group in remaining:
            mask[:, index[group]] = rng.random(n) < probability
    else:
        raise ValueError(f"Unknown mechanism: {scenario.mechanism}")
    return mask


def apply_mask(frame: pd.DataFrame, feature_names: list[str], groups: list[str], mask: np.ndarray) -> pd.DataFrame:
    if mask.shape != (len(frame), len(groups)):
        raise ValueError("Mask shape does not match frame and groups")
    X = frame[feature_names].copy().reset_index(drop=True)
    for gi, group in enumerate(groups):
        for prefix in ("latest__", "mean6h__"):
            column = prefix + group
            if column in X.columns:
                X.loc[mask[:, gi], column] = np.nan
    return X


def mask_digest(mask: np.ndarray) -> str:
    return sha256(np.ascontiguousarray(mask, dtype=np.bool_).tobytes()).hexdigest()


def mask_stats(mask: np.ndarray, groups: list[str]) -> dict[str, Any]:
    if mask.ndim != 2 or mask.shape[1] != len(groups):
        raise ValueError("Invalid mask")
    return {"rows": int(mask.shape[0]), "groups": len(groups), "missing_fraction": float(mask.mean()), "rows_with_missing_fraction": float(mask.any(axis=1).mean()), "always_missing_groups": [group for gi, group in enumerate(groups) if mask[:, gi].all()], "per_group_missing_fraction": {group: float(mask[:, gi].mean()) for gi, group in enumerate(groups)}, "mask_sha256": mask_digest(mask)}
