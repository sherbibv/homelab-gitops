"""Exercise promotion against disposable local Git remotes, never GitHub."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "ci/scripts/promote_release.py"


def git(root, *args, check=True):
    return subprocess.run(["git", "-C", str(root), *args], check=check,
                          capture_output=True, text=True).stdout.strip()


class ReleasePromotionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.remote = Path(self.tmp.name) / "remote.git"
        self.repo = Path(self.tmp.name) / "repo"
        subprocess.run(["git", "init", "--bare", "-q", str(self.remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        git(self.repo, "config", "user.name", "fixture")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        git(self.repo, "remote", "add", "origin", str(self.remote))
        self.first = self.commit("first")
        git(self.repo, "push", "origin", "main", "HEAD:release")
        self.second = self.commit("second")
        git(self.repo, "push", "origin", "main")

    def commit(self, text):
        (self.repo / "fixture").write_text(text)
        git(self.repo, "add", "fixture")
        git(self.repo, "commit", "-qm", text)
        return git(self.repo, "rev-parse", "HEAD")

    def promote(self, candidate=None, baseline=None):
        return subprocess.run(["python3", str(MODULE), "--repo", str(self.repo),
                               "--candidate", candidate or self.second,
                               "--baseline", baseline or self.first],
                              capture_output=True, text=True)

    def release(self):
        return git(self.remote, "rev-parse", "refs/heads/release")

    def test_promotes_the_exact_validated_commit(self):
        result = self.promote()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.release(), self.second)

    def test_stale_candidate_cannot_deploy_after_newer_main(self):
        self.commit("newer main")
        git(self.repo, "push", "origin", "main")
        result = self.promote()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.release(), self.first)

    def test_changed_release_requires_revalidation_of_deletion_baseline(self):
        git(self.repo, "push", "origin", "main:release")
        third = self.commit("third")
        git(self.repo, "push", "origin", "main")
        result = self.promote(candidate=third)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.release(), self.second)

    def test_missing_release_is_not_created_implicitly(self):
        git(self.repo, "push", "origin", ":release")
        result = self.promote()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(git(self.remote, "show-ref", "--verify", "refs/heads/release", check=False), "")

    def test_non_fast_forward_is_rejected(self):
        git(self.repo, "checkout", "--orphan", "unrelated")
        unrelated = self.commit("unrelated")
        git(self.repo, "push", "--force", "origin", "HEAD:main")
        result = self.promote(candidate=unrelated)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.release(), self.first)

    def test_invalid_sha_is_rejected_before_git(self):
        result = self.promote(candidate="main")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.release(), self.first)

    def test_concurrent_main_advance_keeps_exact_validated_candidate_not_new_tip(self):
        spec = importlib.util.spec_from_file_location("promote_release", MODULE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        newer = self.commit("new main not validated by this run")
        original = getattr(module, "git")
        def advance_main(repo, *args):
            if args and args[0] == "push":
                git(self.repo, "push", "origin", "main")
            return original(repo, *args)
        setattr(module, "git", advance_main)
        module.promote(self.repo, self.second, self.first)
        self.assertEqual(self.release(), self.second)
        self.assertEqual(git(self.remote, "rev-parse", "refs/heads/main"), newer)

    def test_push_ref_race_uses_compare_and_swap(self):
        spec = importlib.util.spec_from_file_location("promote_release", MODULE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        git(self.repo, "checkout", "-qb", "competitor", self.first)
        competitor = self.commit("competing release")
        git(self.repo, "checkout", "main")
        # A concurrent push after the preflight cannot silently change the
        # release tree underneath a validation performed against first.
        original = getattr(module, "git")
        def race(repo, *args):
            if args and args[0] == "push":
                git(self.repo, "push", "origin", f"{competitor}:release")
            return original(repo, *args)
        setattr(module, "git", race)
        with self.assertRaises(module.PromotionError):
            module.promote(self.repo, self.second, self.first)
        self.assertEqual(self.release(), competitor)
