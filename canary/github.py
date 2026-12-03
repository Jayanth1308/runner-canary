"""Read job history from the GitHub REST API (read-only).

Needs a token with `actions:read` (and `checks:read` for annotations). In a
workflow, the default GITHUB_TOKEN with those permissions is enough.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

from canary.jobs import Job, from_api, pool_of

API = "https://api.github.com"


class GitHub:
    def __init__(self, token: str | None = None, api: str = API) -> None:
        self.token = token or os.environ.get("GITHUB_TOKEN", "")
        self.api = api

    def get(self, path: str, params: dict | None = None) -> dict | list:
        url = f"{self.api}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def jobs_since(self, repo: str, since: datetime, scale_sets: set[str], max_runs: int = 300) -> list[Job]:
        """Completed jobs on the given scale sets for runs created since `since`."""
        created = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        jobs: list[Job] = []
        page = 1
        seen_runs = 0
        while seen_runs < max_runs:
            data = self.get(
                f"/repos/{repo}/actions/runs", {"created": f">={created}", "status": "completed", "per_page": 100, "page": page}
            )
            runs = data.get("workflow_runs", [])
            if not runs:
                break
            for run in runs:
                seen_runs += 1
                for raw in self.get(f"/repos/{repo}/actions/runs/{run['id']}/jobs", {"per_page": 100}).get("jobs", []):
                    if pool_of(raw, scale_sets) is None:
                        continue
                    annotations: tuple[str, ...] = ()
                    if raw.get("conclusion") in ("failure", "cancelled"):
                        annotations = self.annotations(repo, raw["id"])
                    jobs.append(from_api(raw, annotations, scale_sets))
            page += 1
        return jobs

    def annotations(self, repo: str, job_id: int) -> tuple[str, ...]:
        # A job's check run shares its id.
        items = self.get(f"/repos/{repo}/check-runs/{job_id}/annotations")
        return tuple(str(item.get("message", "")) for item in items)


def window(hours: float) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)
