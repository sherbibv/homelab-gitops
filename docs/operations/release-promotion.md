# Validation and release promotion

`main` is the integration branch. Argo CD tracks `release`, which is updated only after validation succeeds on `main`. CI runs static checks only; it does not deploy workloads or hold cluster credentials.

## Validation

The `charts` job runs on pull requests and pushes to `main`:

1. Checks out the exact pull request head SHA or `main` push SHA.
2. Freezes `origin/release` as the comparison baseline, falling back to the pull request base or pre-push SHA only before `release` exists.
3. Checks whitespace with `git diff --check`.
4. Scans the tracked tree and new commit history with Gitleaks, rejecting scanner findings and errors.
5. Renders the enabled app-of-apps hierarchy, runs the test suite, and lints standalone charts.
6. Validates schemas and resource inventories against `ci/validation.yaml`; unacknowledged deletions fail.

CI prints summaries only and withholds raw rendered manifests and scanner output.

## Promotion

When `RELEASE_PROMOTION_ENABLED=true`, the `promote` job runs after a successful `charts` job on a push to `main`. It advances `release` to the exact tested commit using a fast-forward check, compare-and-swap lease, and remote readback. It never creates a commit or edits `release` independently.

A failed validation leaves `release` unchanged. A stale candidate or moved baseline requires a fresh validation run; promotion never retries with an unvalidated commit.

## Rollback

Revert the change on `main`, let validation pass, and promote the revert. If promotion is broken, disable `RELEASE_PROMOTION_ENABLED` with approval and keep Argo CD on the last approved `release` commit.

## Local verification

Use Helm v4.3.3 and PyYAML 6.0.3. From the repository root:

```sh
bash ci/scripts/install-tools.sh "$HOME/.cache/homelab-validation/bin"
export PATH="$HOME/.cache/homelab-validation/bin:$PATH"
export HELM=helm GITLEAKS=gitleaks KUBECONFORM=kubeconform
bash ci/scripts/build-chart-dependencies.sh
python3 -m unittest discover -s tests -v
python3 ci/scripts/render_validation.py --root . \
  --baseline-root /path/to/isolated-baseline --kubeconform kubeconform
bash ci/scripts/scan-secrets.sh . gitleaks <baseline-sha>
git diff --check <baseline-sha>...HEAD
```

The installer supports Linux x86_64. Commit changes before the final Gitleaks scan; it reads committed content.

## Protected release branch

When the repository uses branch protection/rulesets, `release` must still allow the CI promotion job to update it:

- Seed `release` at the initial validated commit **before** enabling protection or setting `RELEASE_PROMOTION_ENABLED=true`; validation fails closed if `release` is absent when promotion is enabled.
- Protect `main` with pull requests and the required `charts` validation check.
- Protect `release` against deletion and non-fast-forward updates. Keep the ruleset free of a pull-request requirement unless a bypass-capable actor exists: the promotion job uses `GITHUB_TOKEN` and a fast-forward `--force-with-lease` push. On a personal repository GitHub Actions cannot be added as a ruleset bypass actor, so a pull-request rule on `release` blocks CI promotion; use an organization/personal ruleset with a suitable bypass actor if you require PRs on `release`.
- The promotion script verifies fast-forward ancestry and uses `--force-with-lease` as a compare-and-swap before pushing. Test the first promotion after enabling the ruleset; if the ruleset rejects the lease even for a fast-forward update, adjust that rule rather than bypassing validation.
- Keep `RELEASE_PROMOTION_ENABLED` off until the ruleset and seed are verified. After enabling it, confirm the release readback equals the tested `main` SHA.
