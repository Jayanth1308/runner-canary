# Runner canary

Canary rollout for ephemeral GitHub Actions runner images on [actions-runner-controller](https://github.com/actions/actions-runner-controller) (ARC): pinned images, a canary scale set, and a controller that reads real job history and decides **promote**, **hold** or **rollback**.

> **About this repo.** This is a public, runnable example of the approach I use for self-hosted runners. It is not the production setup I run at work, which stays private. Job data in `tests/fixtures/` is synthetic.

## The problem it solves

Ephemeral runners fail in ways that look like flaky CI:

- **Self-update mid-life.** A runner that downloads a new version and restarts itself can end its pod while a job is still assigned. The job fails with "The runner has received a shutdown signal", and the cause is the runner, not the code.
- **Fleet-wide image changes.** A new runner image that reaches every runner at once turns one bad build into an outage for every pipeline.
- **The wrong signal.** Judging an image by "did builds pass" mixes test failures with runner failures, so a broken image hides behind normal red builds.

## How it works

```
actions/runner release ─▶ runner-image.yml ─▶ build + push ─▶ PR: canary scale set → new image
                                                                       │ (GitOps applies deploy/arc)
real jobs on runner-canary and runner-stable ◀─────────────────────────┘
        │
        ▼
canary-evaluate.yml ─▶ python -m canary evaluate ─▶ promote → PR: stable → new image
                                                    hold    → keep baking
                                                    rollback → PR: canary → stable image
```

| Piece | What it does |
|---|---|
| [`image/Dockerfile`](image/Dockerfile) | Built `FROM ghcr.io/actions/actions-runner` at a **pinned** version. Versions move only through this pipeline. |
| [`image/entrypoint.sh`](image/entrypoint.sh) | For Docker or VM hosts: registers one `--ephemeral --disableupdate` runner and forwards SIGTERM so a running job can finish within the grace period. ARC scale sets use `run.sh` with a just-in-time config instead. |
| [`deploy/arc/`](deploy/arc/) | Helm values for two `gha-runner-scale-set` releases: `runner-stable` and `runner-canary`. Workflows pick a pool with `runs-on`. |
| [`rollout.yaml`](rollout.yaml) | The two pools, their images, and the gates. |
| [`canary/`](canary/) | Reads job history from the GitHub API, classifies failures, compares canary with stable, and decides. |
| [`deploy/prometheus/runner-alerts.yml`](deploy/prometheus/runner-alerts.yml) | Slow job startup, scale set pinned at max, canary rollback, canary stuck. |

### What counts against an image

Only jobs the **runner** lost: a shutdown signal, lost communication with GitHub, or a runner that failed to start. These are read from the job's annotations. A job that failed because a test failed does not count.

### Gates (from `rollout.yaml`)

| Gate | Default | On failure |
|---|---|---|
| Runner-lost rate | ≤ 2%, and ≤ stable + 1 point | rollback |
| Queue-to-start p95 | ≤ 120 s, and ≤ 1.5× stable | rollback |
| Jobs on canary | ≥ 30 | hold |
| Bake time since first canary job | ≥ 6 h | hold |

A failed gate wins over "not enough evidence": a canary already losing runners comes off even after ten jobs.

## Try it

```bash
pip install -r requirements.txt

# Decisions on recorded job histories (synthetic):
python -m canary evaluate --jobs tests/fixtures/jobs-healthy.json      # promote
python -m canary evaluate --jobs tests/fixtures/jobs-runner-lost.json  # rollback: 3 of 25 jobs lost to the runner
python -m canary evaluate --jobs tests/fixtures/jobs-too-early.json    # hold: 12 jobs, 2 h baked
python -m canary evaluate --jobs tests/fixtures/jobs-slow-start.json   # rollback: startup p95 above the gate

# Against a real repository (needs a token with actions:read and checks:read):
GITHUB_TOKEN=... python -m canary evaluate --repo OWNER/REPO --hours 24 --metrics-out canary.prom

# Move a pool to a new pinned image (rollout.yaml and the ARC values together):
python -m canary set-image canary ghcr.io/OWNER/actions-runner:2.338.2-2
```

Example output:

```json
{
  "action": "rollback",
  "reasons": ["runner-lost rate 12.0% is above 2.0% (3/25 jobs)", "runner-lost rate is 12.0% worse than stable (0.0%)"],
  "canary": { "image": "ghcr.io/jayanth1308/actions-runner:2.338.2-1", "jobs": 25, "runner_lost_rate": 0.12 }
}
```

## Deploy the scale sets

```bash
helm install arc --namespace arc-systems --create-namespace \
  oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set-controller

for pool in stable canary; do
  helm upgrade --install "runner-$pool" -n arc-runners --create-namespace \
    oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set \
    -f "deploy/arc/values-$pool.yaml"
done
```

Point a few low-risk workflows at `runs-on: runner-canary` so the canary sees real traffic. Everything else stays on `runner-stable`.

Runner versions have to stay current: GitHub stops sending jobs to runners that fall too far behind the latest release. That is why `runner-image.yml` checks for a new release every week instead of letting runners update themselves.

## Tests and CI

- **Unit tests:** policy validation (pinned tags only, separate scale sets), failure classification (shutdown and lost-communication count; test failures do not), percentiles, every decision path, and `set-image`.
- **Image:** hadolint, shellcheck, `docker build`, and a check that the runner binary in the image matches the pinned version.
- **Manifests:** `helm template` for both scale sets.
