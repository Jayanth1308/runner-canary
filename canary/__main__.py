"""Evaluate the canary.

    python -m canary evaluate --policy rollout.yaml --repo OWNER/REPO
    python -m canary evaluate --policy rollout.yaml --jobs tests/fixtures/jobs-healthy.json

Prints the decision as JSON. With --github-output, also writes `action=` for a
workflow step. With --metrics-out, writes Prometheus text for the node_exporter
textfile collector so Grafana can show canary against stable.

Exit code: 0 promote or hold, 2 rollback.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from canary import jobs as jobs_mod
from canary.decide import ROLLBACK, decide
from canary.github import GitHub, window
from canary.policy import load


def _load_fixture(path: Path, pools: set[str]) -> list[jobs_mod.Job]:
    data = json.loads(path.read_text())
    return [jobs_mod.from_api(raw, tuple(raw.get("annotations", ())), pools) for raw in data["jobs"]]


def _metrics(stats: list[jobs_mod.PoolStats], action: str) -> str:
    lines = [
        "# HELP runner_canary_jobs Completed jobs in the evaluation window.",
        "# TYPE runner_canary_jobs gauge",
    ]
    for s in stats:
        lines.append(f'runner_canary_jobs{{scale_set="{s.scale_set}"}} {s.jobs}')
    lines += [
        "# HELP runner_canary_runner_lost_rate Jobs lost to the runner / completed jobs.",
        "# TYPE runner_canary_runner_lost_rate gauge",
    ]
    for s in stats:
        lines.append(f'runner_canary_runner_lost_rate{{scale_set="{s.scale_set}"}} {s.runner_lost_rate:.6f}')
    lines += ["# HELP runner_canary_startup_p95_seconds Queue-to-start p95.", "# TYPE runner_canary_startup_p95_seconds gauge"]
    for s in stats:
        if s.startup_p95_seconds is not None:
            lines.append(f'runner_canary_startup_p95_seconds{{scale_set="{s.scale_set}"}} {s.startup_p95_seconds:.3f}')
    lines += ["# HELP runner_canary_decision 1 for the current decision.", "# TYPE runner_canary_decision gauge"]
    for candidate in ("promote", "hold", "rollback"):
        lines.append(f'runner_canary_decision{{action="{candidate}"}} {1 if candidate == action else 0}')
    return "\n".join(lines) + "\n"


def evaluate(args: argparse.Namespace) -> int:
    policy = load(args.policy)
    pools = {policy.stable.scale_set, policy.canary.scale_set}
    if args.jobs:
        jobs = _load_fixture(args.jobs, pools)
        now = datetime.fromisoformat(json.loads(args.jobs.read_text())["now"].replace("Z", "+00:00"))
    else:
        if not args.repo:
            print("--repo or --jobs is required", file=sys.stderr)
            return 1
        jobs = GitHub().jobs_since(args.repo, window(args.hours), pools)
        now = datetime.now(UTC)

    canary = jobs_mod.summarize(jobs, policy.canary.scale_set)
    stable = jobs_mod.summarize(jobs, policy.stable.scale_set)
    decision = decide(canary, stable, policy.gates, now)

    report = {
        **decision.as_dict(),
        "canary": {
            "image": policy.canary.image,
            "jobs": canary.jobs,
            "runner_lost_rate": round(canary.runner_lost_rate, 4),
            "startup_p95_seconds": canary.startup_p95_seconds,
        },
        "stable": {
            "image": policy.stable.image,
            "jobs": stable.jobs,
            "runner_lost_rate": round(stable.runner_lost_rate, 4),
            "startup_p95_seconds": stable.startup_p95_seconds,
        },
    }
    print(json.dumps(report, indent=2))

    if args.github_output or os.environ.get("GITHUB_OUTPUT"):
        with open(args.github_output or os.environ["GITHUB_OUTPUT"], "a") as out:
            out.write(f"action={decision.action}\n")
            out.write(f"image={policy.canary.image}\n")
    if args.metrics_out:
        args.metrics_out.write_text(_metrics([canary, stable], decision.action))
    return 2 if decision.action == ROLLBACK else 0


IMAGE_LINE = re.compile(r"^(\s*image:\s*)(\S+)\s*$", re.MULTILINE)


def set_image(args: argparse.Namespace) -> int:
    """Point one pool at a new image in rollout.yaml and in that pool's ARC values file."""
    if ":" not in args.image.rsplit("/", 1)[-1] or args.image.endswith(":latest"):
        print(f"pin a version tag, got {args.image!r}", file=sys.stderr)
        return 1
    policy_text = args.policy.read_text()
    section = re.search(rf"^{args.pool}:\n(?:[ \t].*\n?)*", policy_text, re.MULTILINE)
    if not section:
        print(f"{args.policy}: no '{args.pool}:' section", file=sys.stderr)
        return 1
    updated = IMAGE_LINE.sub(lambda m: m.group(1) + args.image, section.group(0), count=1)
    args.policy.write_text(policy_text[: section.start()] + updated + policy_text[section.end() :])
    load(args.policy)  # still valid

    values = args.values_dir / f"values-{args.pool}.yaml"
    text, count = IMAGE_LINE.subn(lambda m: m.group(1) + args.image, values.read_text(), count=1)
    if count != 1:
        print(f"{values}: no image line", file=sys.stderr)
        return 1
    values.write_text(text)
    print(f"{args.pool} -> {args.image}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="canary")
    sub = parser.add_subparsers(dest="command", required=True)
    ev = sub.add_parser("evaluate", help="decide promote / hold / rollback")
    ev.add_argument("--policy", type=Path, default=Path("rollout.yaml"))
    ev.add_argument("--repo", help="OWNER/REPO to read job history from")
    ev.add_argument("--hours", type=float, default=24, help="evaluation window")
    ev.add_argument("--jobs", type=Path, help="read jobs from a JSON fixture instead of the API")
    ev.add_argument("--github-output", help="file to append step outputs to")
    ev.add_argument("--metrics-out", type=Path, help="write Prometheus textfile metrics here")
    si = sub.add_parser("set-image", help="point a pool at a new pinned image")
    si.add_argument("pool", choices=["stable", "canary"])
    si.add_argument("image")
    si.add_argument("--policy", type=Path, default=Path("rollout.yaml"))
    si.add_argument("--values-dir", type=Path, default=Path("deploy/arc"))
    args = parser.parse_args(argv)
    return evaluate(args) if args.command == "evaluate" else set_image(args)


if __name__ == "__main__":
    raise SystemExit(main())
