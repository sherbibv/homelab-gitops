"""Baseline selection must use release, not a possibly failed main predecessor."""
import json
import subprocess
import unittest
from pathlib import Path

import test_release_promotion as promotion_tests
from test_release_promotion import git

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ci/scripts/validation_refs.py"


class ValidationRefsTest(unittest.TestCase):
    repo: Path
    first: str
    second: str
    tmp: object
    setUp = promotion_tests.ReleasePromotionTest.setUp
    commit = promotion_tests.ReleasePromotionTest.commit

    def select(self, *args):
        return subprocess.run(["python3", str(SCRIPT), "--repo", str(self.repo),
                               "--candidate", self.second, "--fallback", self.second,
                               "--baseline-dir", str(Path(self.tmp.name) / "baseline"),
                               *args], capture_output=True, text=True)

    def test_existing_release_wins_over_main_or_pr_base(self):
        result = self.select()
        self.assertEqual(result.returncode, 0, result.stderr)
        selection = json.loads(result.stdout)
        self.assertEqual(selection["baseline_sha"], self.first)
        self.assertEqual(git(selection["baseline_root"], "rev-parse", "HEAD"), self.first)

    def test_missing_release_uses_explicit_fallback_before_activation(self):
        git(self.repo, "push", "origin", ":release")
        result = self.select()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["baseline_sha"], self.second)

    def test_enabled_promotion_requires_seeded_release(self):
        git(self.repo, "push", "origin", ":release")
        result = self.select("--require-release")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Release does not exist", result.stderr)

    def test_descendant_ref_cannot_masquerade_as_release(self):
        git(self.repo, "push", "origin", ":release")
        git(self.repo, "push", "origin", "HEAD:release/old")
        result = self.select("--require-release")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Release does not exist", result.stderr)

    def test_wrong_checkout_is_rejected(self):
        git(self.repo, "checkout", "--detach", self.first)
        result = self.select()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Checkout", result.stderr)
