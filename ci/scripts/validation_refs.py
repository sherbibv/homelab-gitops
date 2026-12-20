#!/usr/bin/env python3
"""Freeze the release comparison ref and make an isolated render-only checkout."""
import argparse
import json
import re
import sys
from pathlib import Path

from promote_release import PromotionError, git


def select(repo, candidate, fallback, baseline_dir, require_release=False):
    if not re.fullmatch(r"[0-9a-f]{40}", candidate):
        raise PromotionError("Candidate must be a full commit SHA")
    if git(repo, "rev-parse", "HEAD") != candidate:
        raise PromotionError("Checkout does not equal the exact candidate SHA")
    # checkout fetch-depth: 0 already fetched all branch tips using its
    # short-lived token. Validation deliberately retains no Git credentials.
    fetched = dict(line.split() for line in git(
        repo, "for-each-ref", "--format=%(refname) %(objectname)",
        "refs/remotes/origin/release").splitlines())
    release = fetched.get("refs/remotes/origin/release")
    if release:
        baseline = release
    else:
        if require_release:
            raise PromotionError("Release does not exist; seed it separately with approval")
        if not re.fullmatch(r"[0-9a-f]{40}", fallback) or fallback == "0" * 40:
            raise PromotionError("No release: a valid PR base or pre-push SHA is required")
        baseline = fallback
    git(repo, "cat-file", "-e", f"{baseline}^{{commit}}")
    # Capture diff output: whitespace failures can include raw source lines.
    try:
        git(repo, "diff", "--check", f"{baseline}...{candidate}")
    except PromotionError:
        raise PromotionError("Whitespace validation failed for baseline...candidate") from None
    git(repo, "worktree", "add", "--detach", str(baseline_dir), baseline)
    return {"candidate_sha": candidate, "baseline_sha": baseline,
            "baseline_root": str(baseline_dir.resolve()),
            "release_exists": str(bool(release)).lower()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--fallback", default="")
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--require-release", action="store_true")
    parser.add_argument("--output-file", type=Path)
    args = parser.parse_args()
    try:
        selection = select(args.repo, args.candidate, args.fallback,
                           args.baseline_dir, args.require_release)
    except PromotionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.output_file:
        with args.output_file.open("a") as output:
            for key, value in selection.items():
                output.write(f"{key}={value}\n")
    print(json.dumps(selection))
    return 0


if __name__ == "__main__":
    sys.exit(main())
