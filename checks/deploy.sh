#!/usr/bin/env bash
# Simulated deploy of one verified wheel. Usage: deploy.sh <wheel>
set -euo pipefail
gh attestation verify "$1" --repo "$REPO" --source-ref refs/heads/main \
  --signer-workflow "$SIGNER_WORKFLOW"
venv="$(mktemp -d)/venv"
python -m venv "$venv"
"$venv/bin/pip" install --no-cache-dir --no-deps "$1"
"$venv/bin/python" -m policy_reserve.smoke
