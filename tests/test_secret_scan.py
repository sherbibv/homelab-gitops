"""Real scanner smoke tests; canaries are generated, never valid credentials."""
import os
import secrets
import shutil
import string
import subprocess
import unittest
from pathlib import Path

import test_release_promotion as promotion_tests
from test_release_promotion import git

ROOT = Path(__file__).resolve().parents[1]
GITLEAKS = os.environ.get("GITLEAKS", "gitleaks")


@unittest.skipUnless(shutil.which(GITLEAKS), "set GITLEAKS to run the real scanner fixtures")
class SecretScanTest(unittest.TestCase):
    setUp = promotion_tests.ReleasePromotionTest.setUp
    commit = promotion_tests.ReleasePromotionTest.commit

    def scan(self):
        return subprocess.run(["bash", str(ROOT / "ci/scripts/scan-secrets.sh"),
                               str(self.repo), GITLEAKS, self.first],
                              capture_output=True, text=True)

    def test_clean_tracked_tree_passes(self):
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_canary_blocks_without_disclosing_its_value(self):
        canary = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits)
                                 for _ in range(36))
        self.commit("token = '" + canary + "'")
        result = self.scan()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Secret scanning failed", result.stderr)
        self.assertNotIn(canary, result.stdout + result.stderr)

    def test_baseline_canary_in_export_ignored_file_still_blocks(self):
        canary = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits)
                                 for _ in range(36))
        (self.repo / ".gitattributes").write_text("fixture export-ignore\n")
        git(self.repo, "add", ".gitattributes")
        self.first = self.commit("token = '" + canary + "'")
        result = self.scan()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Secret scanning failed", result.stderr)
        self.assertNotIn(canary, result.stdout + result.stderr)

    def test_new_history_is_scanned_even_after_canary_is_removed(self):
        canary = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits)
                                 for _ in range(36))
        self.commit("token = '" + canary + "'")
        self.commit("removed synthetic canary")
        result = self.scan()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Secret scanning failed", result.stderr)
        self.assertNotIn(canary, result.stdout + result.stderr)
