# Ephemeral GitHub Actions runner image.
#
# The runner version is pinned here and only moves through the canary pipeline
# (.github/workflows/runner-image.yml). Runners do not update themselves in place:
# a runner that replaces its own binaries mid-life is how ephemeral pods end up
# shutting down while a job is still assigned.
ARG RUNNER_VERSION=2.338.2
FROM ghcr.io/actions/actions-runner:${RUNNER_VERSION}

ARG RUNNER_VERSION
LABEL org.opencontainers.image.source="https://github.com/Jayanth1308/runner-canary" \
      org.opencontainers.image.description="Ephemeral GitHub Actions runner, canary-gated" \
      io.github.actions.runner.version="${RUNNER_VERSION}"

USER root
# Tools most CI jobs expect. Keep this list short; every addition is attack surface and pull time.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git jq unzip zstd \
 && rm -rf /var/lib/apt/lists/*

COPY --chmod=0755 entrypoint.sh /usr/local/bin/runner-entrypoint
USER runner

# ARC scale sets start /home/runner/run.sh with a just-in-time config and ignore this.
# For Docker or VM hosts, the entrypoint registers one ephemeral runner and exits after one job.
ENTRYPOINT ["/usr/local/bin/runner-entrypoint"]
