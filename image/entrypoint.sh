#!/usr/bin/env bash
# Register one ephemeral runner, run one job, exit.
#
# Required: RUNNER_URL (org or repo URL), RUNNER_TOKEN (registration token)
# Optional: RUNNER_LABELS (comma-separated), RUNNER_NAME, RUNNER_GROUP
set -euo pipefail

: "${RUNNER_URL:?set RUNNER_URL}"
: "${RUNNER_TOKEN:?set RUNNER_TOKEN}"
cd /home/runner

./config.sh \
  --unattended \
  --ephemeral \
  --disableupdate \
  --url "${RUNNER_URL}" \
  --token "${RUNNER_TOKEN}" \
  --name "${RUNNER_NAME:-$(hostname)}" \
  --labels "${RUNNER_LABELS:-self-hosted}" \
  ${RUNNER_GROUP:+--runnergroup "${RUNNER_GROUP}"}

# Forward SIGTERM to the runner and wait, so a job in progress can finish within
# the pod's termination grace period instead of being cut off.
./run.sh &
child=$!
trap 'kill -TERM "${child}" 2>/dev/null; wait "${child}"' TERM INT
wait "${child}"
