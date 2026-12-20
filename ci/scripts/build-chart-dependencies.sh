#!/usr/bin/env bash
# Build Helm chart dependencies for a clean checkout.
# Usage: bash ci/scripts/build-chart-dependencies.sh [REPO_ROOT]
set -euo pipefail
root="${1:-$(cd "$(dirname "$0")/../.." && pwd)}"
cd "$root"

index=0
while IFS= read -r repo; do
    [ -n "$repo" ] || continue
    helm repo add "homelab-dep-$index" "$repo" --force-update >/dev/null
    index=$((index + 1))
done < <(grep -rh '^\s*repository:' charts/*/*/*/Chart.yaml | sed 's/.*repository:[[:space:]]*//' | sort -u)
helm repo update >/dev/null

while IFS= read -r chart; do
    [ -n "$chart" ] || continue
    helm dependency build "$(dirname "$chart")"
done < <(grep -rl '^dependencies:' charts/*/*/*/Chart.yaml)
