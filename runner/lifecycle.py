"""Ephemeral runner image rollout.

A runner stays up through its own update. A new image is promoted only after
the canary passes.
"""

from __future__ import annotations


def self_update(state: str) -> str:
    if state != "running":
        raise RuntimeError(f"cannot update from {state}")
    return "running"


def promote(canary_passed: bool) -> str:
    if canary_passed:
        return "promoted"
    return "held"
