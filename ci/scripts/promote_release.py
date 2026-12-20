#!/usr/bin/env python3
"""Advance an existing release ref to a validated SHA, never create a commit.

The caller must gate this on successful validation and pass the exact baseline
used for deletion checks. Only the approved workflow job supplies credentials.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path


class PromotionError(RuntimeError):
    pass


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args],
                            capture_output=True, text=True)
    if result.returncode:
        # Remote errors may contain credential-bearing URLs. Do not echo them.
        raise PromotionError(f"Git {args[0]} failed; release was not confirmed updated")
    return result.stdout.strip()


def promote(repo, candidate, baseline):
    for value in (candidate, baseline):
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise PromotionError("Candidate and baseline must be full commit SHAs")
    refs = dict(line.split()[::-1] for line in git(
        repo, "ls-remote", "--heads", "origin", "main", "release").splitlines())
    if "refs/heads/release" not in refs:
        raise PromotionError("Release does not exist; seed it separately with approval")
    if refs.get("refs/heads/main") != candidate:
        raise PromotionError("Stale candidate: main no longer equals the tested SHA")
    if refs["refs/heads/release"] != baseline:
        raise PromotionError("Release changed since validation; rerun validation")
    git(repo, "fetch", "--no-tags", "origin", baseline, candidate)
    try:
        git(repo, "merge-base", "--is-ancestor", baseline, candidate)
    except PromotionError:
        raise PromotionError("Release update is not a fast-forward") from None
    # An explicit lease is compare-and-swap, not permission to rewind: the
    # ancestry check above is mandatory. A concurrent release move fails closed.
    git(repo, "push", f"--force-with-lease=refs/heads/release:{baseline}",
        "origin", f"{candidate}:refs/heads/release")
    actual = git(repo, "ls-remote", "--heads", "origin", "release").split()
    if not actual or actual[0] != candidate:
        raise PromotionError("Release readback does not match the tested SHA")
    print(f"Release now points to validated commit {candidate}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline", required=True)
    args = parser.parse_args()
    try:
        promote(args.repo, args.candidate, args.baseline)
    except PromotionError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
