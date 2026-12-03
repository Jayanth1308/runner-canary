"""Turn GitHub Actions job records into per-pool runner statistics.

Only failures the runner caused count against an image. A failing test is the
code's problem; a job that died because the runner shut down mid-job, lost
contact with GitHub, or never started is the image's problem.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

# Messages GitHub attaches to a job when the runner, not the code, ended it.
RUNNER_LOST_MARKERS = (
    "the runner has received a shutdown signal",
    "lost communication with the server",
    "the self-hosted runner lost communication",
    "the operation was canceled because the runner",
    "runner failed to start",
)


@dataclass(frozen=True)
class Job:
    id: int
    scale_set: str | None
    conclusion: str | None
    created_at: datetime
    started_at: datetime | None
    annotations: tuple[str, ...] = ()

    @property
    def startup_seconds(self) -> float | None:
        if self.started_at is None:
            return None
        return max(0.0, (self.started_at - self.created_at).total_seconds())

    @property
    def runner_lost(self) -> bool:
        if self.conclusion not in ("failure", "cancelled"):
            return False
        text = " ".join(self.annotations).lower()
        return any(marker in text for marker in RUNNER_LOST_MARKERS)


@dataclass(frozen=True)
class PoolStats:
    scale_set: str
    jobs: int
    runner_lost: int
    startup_p95_seconds: float | None
    first_job_at: datetime | None

    @property
    def runner_lost_rate(self) -> float:
        return self.runner_lost / self.jobs if self.jobs else 0.0


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def pool_of(raw: dict, pools: set[str] | None = None) -> str | None:
    """The scale set a job ran on.

    With actions-runner-controller, workflows target a scale set by name in
    `runs-on`, so the name appears in the job's `labels`.
    """
    labels = list(raw.get("labels") or [])
    if pools is not None:
        return next((label for label in labels if label in pools), None)
    return labels[0] if labels else None


def from_api(raw: dict, annotations: tuple[str, ...] = (), pools: set[str] | None = None) -> Job:
    """Build a Job from a GitHub REST `GET /actions/runs/{id}/jobs` entry."""
    scale_set = pool_of(raw, pools)
    return Job(
        id=int(raw["id"]),
        scale_set=scale_set,
        conclusion=raw.get("conclusion"),
        created_at=_parse_time(raw["created_at"]),
        started_at=_parse_time(raw.get("started_at")),
        annotations=annotations,
    )


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None for no data."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q * len(ordered)))
    return ordered[rank - 1]


def summarize(jobs: list[Job], scale_set: str) -> PoolStats:
    pool = [j for j in jobs if j.scale_set == scale_set and j.conclusion is not None]
    startups = [s for j in pool if (s := j.startup_seconds) is not None]
    return PoolStats(
        scale_set=scale_set,
        jobs=len(pool),
        runner_lost=sum(1 for j in pool if j.runner_lost),
        startup_p95_seconds=percentile(startups, 0.95),
        first_job_at=min((j.created_at for j in pool), default=None),
    )
