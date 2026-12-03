"""Decide what to do with the canary image.

    promote  - enough jobs, baked long enough, every gate passed
    hold     - not enough evidence yet; keep watching
    rollback - a gate failed; take the canary image off the canary scale set

A gate failure wins over "not enough evidence": a canary that already loses
runners should come off even if it has only run ten jobs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from canary.jobs import PoolStats
from canary.policy import Gates

PROMOTE, HOLD, ROLLBACK = "promote", "hold", "rollback"


@dataclass
class Decision:
    action: str
    reasons: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"action": self.action, "reasons": self.reasons, "checks": self.checks}


def decide(canary: PoolStats, stable: PoolStats, gates: Gates, now: datetime) -> Decision:
    failures: list[str] = []
    waiting: list[str] = []
    checks: dict[str, bool] = {}

    # Runner-lost rate: absolute ceiling, and no worse than stable by more than the margin.
    lost = canary.runner_lost_rate
    checks["runner_lost_rate"] = lost <= gates.max_runner_lost_rate
    if not checks["runner_lost_rate"]:
        failures.append(f"runner-lost rate {lost:.1%} is above {gates.max_runner_lost_rate:.1%} ({canary.runner_lost}/{canary.jobs} jobs)")
    if stable.jobs:
        margin = lost - stable.runner_lost_rate
        checks["runner_lost_vs_stable"] = margin <= gates.max_runner_lost_rate_vs_stable
        if not checks["runner_lost_vs_stable"]:
            failures.append(f"runner-lost rate is {margin:.1%} worse than stable ({stable.runner_lost_rate:.1%})")

    # Startup time: absolute ceiling, and relative to stable when both have data.
    p95 = canary.startup_p95_seconds
    if p95 is not None:
        checks["startup_p95"] = p95 <= gates.max_startup_p95_seconds
        if not checks["startup_p95"]:
            failures.append(f"startup p95 {p95:.0f}s is above {gates.max_startup_p95_seconds:.0f}s")
        if stable.startup_p95_seconds:
            ratio = p95 / stable.startup_p95_seconds
            checks["startup_vs_stable"] = ratio <= gates.max_startup_p95_vs_stable
            if not checks["startup_vs_stable"]:
                failures.append(f"startup p95 is {ratio:.1f}x stable ({stable.startup_p95_seconds:.0f}s)")

    # Evidence: enough jobs, over enough time.
    checks["min_jobs"] = canary.jobs >= gates.min_jobs
    if not checks["min_jobs"]:
        waiting.append(f"{canary.jobs}/{gates.min_jobs} jobs on the canary")
    baked = (now - canary.first_job_at).total_seconds() if canary.first_job_at else 0
    checks["min_bake"] = baked >= gates.min_bake_seconds
    if not checks["min_bake"]:
        waiting.append(f"baked {baked / 3600:.1f}h of {gates.min_bake_seconds / 3600:.1f}h")

    if failures:
        return Decision(ROLLBACK, failures, checks)
    if waiting:
        return Decision(HOLD, waiting, checks)
    return Decision(PROMOTE, ["all gates passed"], checks)
