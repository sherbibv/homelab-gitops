#!/usr/bin/env bash
set -euo pipefail
root="${1:?usage: scan-secrets.sh REPOSITORY GITLEAKS BASELINE_SHA}"
scanner="${2:?gitleaks executable required}"
baseline="${3:?baseline SHA required}"
config="$(cd "$(dirname "$0")/../../ci" && pwd)/gitleaks.toml"
scratch="$(mktemp -d)"
cleanup() {
  git -C "$root" worktree remove --force "$scratch/source" >/dev/null 2>&1 || true
  rm -rf "$scratch"
}
trap cleanup EXIT
mkdir "$scratch/ignore"
# A real checkout includes export-ignore files, unlike git archive. It is
# detached at the tested commit, so local unstaged files are never substituted.
git -C "$root" worktree add --quiet --detach "$scratch/source" HEAD
# Do not print scanner output: even redacted reports may include sensitive
# context. Ignore inline suppressions and use only the reviewed CI config.
flags=(--config "$config" --redact=100 --no-banner --no-color
       --ignore-gitleaks-allow --gitleaks-ignore-path "$scratch/ignore")
if ! "$scanner" dir "$scratch/source" "${flags[@]}" >"$scratch/tree.log" 2>&1; then
  printf '%s\n' 'Secret scanning failed in the tracked tree (findings or scanner error); output withheld.' >&2
  exit 1
fi
if ! "$scanner" git "$root" --log-opts="$baseline..HEAD" "${flags[@]}" >"$scratch/history.log" 2>&1; then
  printf '%s\n' 'Secret scanning failed in new commit history (findings or scanner error); output withheld.' >&2
  exit 1
fi
printf '%s\n' 'Secret scanning passed for the tracked tree and new commit history.'
