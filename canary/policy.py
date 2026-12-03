"""Load and validate the rollout policy."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_DURATION = re.compile(r"^(\d+)([mhd])$")
_SECONDS = {"m": 60, "h": 3600, "d": 86400}


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Pool:
    scale_set: str
    image: str


@dataclass(frozen=True)
class Gates:
    min_jobs: int
    min_bake_seconds: int
    max_runner_lost_rate: float
    max_runner_lost_rate_vs_stable: float
    max_startup_p95_seconds: float
    max_startup_p95_vs_stable: float


@dataclass(frozen=True)
class Policy:
    stable: Pool
    canary: Pool
    gates: Gates


def parse_duration(value: str) -> int:
    match = _DURATION.match(str(value))
    if not match:
        raise PolicyError(f"expected a duration like 30m, 6h or 2d, got {value!r}")
    return int(match.group(1)) * _SECONDS[match.group(2)]


def _pool(raw: object, name: str) -> Pool:
    if not isinstance(raw, dict) or not raw.get("scale_set") or not raw.get("image"):
        raise PolicyError(f"{name}: needs scale_set and image")
    image = str(raw["image"])
    if ":" not in image.rsplit("/", 1)[-1] or image.endswith(":latest"):
        raise PolicyError(f"{name}.image: pin a version tag, got {image!r}")
    return Pool(scale_set=str(raw["scale_set"]), image=image)


def _rate(raw: dict, key: str) -> float:
    value = raw.get(key)
    if not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise PolicyError(f"gates.{key}: expected a rate between 0 and 1, got {value!r}")
    return float(value)


def _positive(raw: dict, key: str) -> float:
    value = raw.get(key)
    if not isinstance(value, (int, float)) or value <= 0:
        raise PolicyError(f"gates.{key}: expected a positive number, got {value!r}")
    return float(value)


def parse(data: object) -> Policy:
    if not isinstance(data, dict):
        raise PolicyError("policy: expected a mapping")
    stable = _pool(data.get("stable"), "stable")
    canary = _pool(data.get("canary"), "canary")
    if stable.scale_set == canary.scale_set:
        raise PolicyError("stable and canary must use different scale sets")
    raw = data.get("gates")
    if not isinstance(raw, dict):
        raise PolicyError("gates: missing")
    gates = Gates(
        min_jobs=int(_positive(raw, "min_jobs")),
        min_bake_seconds=parse_duration(raw.get("min_bake", "")),
        max_runner_lost_rate=_rate(raw, "max_runner_lost_rate"),
        max_runner_lost_rate_vs_stable=_rate(raw, "max_runner_lost_rate_vs_stable"),
        max_startup_p95_seconds=_positive(raw, "max_startup_p95_seconds"),
        max_startup_p95_vs_stable=_positive(raw, "max_startup_p95_vs_stable"),
    )
    return Policy(stable=stable, canary=canary, gates=gates)


def load(path: str | Path) -> Policy:
    return parse(yaml.safe_load(Path(path).read_text()))
