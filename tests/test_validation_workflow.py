"""Release promotion is gated and PR validation remains read-only."""
import json
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class ValidationWorkflowTest(unittest.TestCase):
    def test_promotion_requires_main_push_and_activation_variable(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/validate.yaml").read_text())
        self.assertIn("promote", workflow["jobs"])
        job = workflow["jobs"]["promote"]
        self.assertEqual(job["needs"], ["charts"])
        for condition in ("github.event_name == 'push'", "github.ref == 'refs/heads/main'",
                          "vars.RELEASE_PROMOTION_ENABLED == 'true'"):
            self.assertIn(condition, job["if"])
        self.assertEqual(job["permissions"], {"contents": "write"})
        self.assertFalse(job["concurrency"]["cancel-in-progress"])
        outputs = workflow["jobs"]["charts"]["outputs"]
        for key in ("candidate_sha", "baseline_sha"):
            self.assertEqual(outputs[key], "${{ steps.refs.outputs." + key + " }}")
        promotion = job["steps"][-1]
        self.assertEqual(promotion["env"]["CANDIDATE_SHA"],
                         "${{ needs.charts.outputs.candidate_sha }}")
        self.assertEqual(promotion["env"]["BASELINE_SHA"],
                         "${{ needs.charts.outputs.baseline_sha }}")
        self.assertIn('--candidate "$CANDIDATE_SHA" --baseline "$BASELINE_SHA"',
                      promotion["run"])

    def test_only_the_promotion_job_has_contents_write(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/validate.yaml").read_text())
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        for name, job in workflow["jobs"].items():
            with self.subTest(job=name):
                effective = job.get("permissions", workflow["permissions"])
                self.assertEqual(effective, {"contents": "write" if name == "promote" else "read"})

    def test_validation_retains_read_only_credentials_and_checks_exact_head(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/validate.yaml").read_text())
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        steps = workflow["jobs"]["charts"]["steps"]
        checkout = steps[0]
        self.assertFalse(checkout["with"]["persist-credentials"])
        self.assertEqual(checkout["with"]["fetch-depth"], 0)
        self.assertIn("github.event.pull_request.head.sha || github.sha", checkout["with"]["ref"])
        commands = "\n".join(step.get("run", "") for step in steps)
        for gate in ("unittest discover -s tests", "['helm', 'lint'", "render_validation.py",
                     "scan-secrets.sh", "validation_refs.py"):
            self.assertIn(gate, commands)

    def test_enabled_applications_render_only_from_release(self):
        from test_render_validation import load_module
        applications = [r for r in load_module().render_hierarchy(ROOT)
                        if r["apiVersion"] == "argoproj.io/v1alpha1" and r["kind"] == "Application"]
        self.assertTrue(applications)
        for app in applications:
            with self.subTest(application=app["metadata"]["name"]):
                self.assertEqual(app["spec"]["source"]["targetRevision"], "release")

    def test_control_plane_updates_are_never_grouped(self):
        renovate = json.loads((ROOT / "renovate.json").read_text())
        for rule in renovate["packageRules"]:
            paths = rule.get("matchFileNames", [])
            if any(path.startswith("charts/apps/core-services/") for path in paths):
                with self.subTest(rule=rule.get("description", rule)):
                    # Grouped core services would upgrade Argo CD, Vault and the
                    # Vault Secrets Operator in one rollout.
                    self.assertNotIn("groupName", rule)
                    self.assertNotIn("groupSlug", rule)

    def test_actions_use_readable_major_tags(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/validate.yaml").read_text())
        uses = [step["uses"] for job in workflow["jobs"].values()
                for step in job.get("steps", []) if "uses" in step]
        self.assertTrue(uses)
        for reference in uses:
            with self.subTest(action=reference):
                # Major tags are deliberate: readable, stable between majors, and
                # Keep CI scripts dependency-free. Digest pinning would add daily churn.
                self.assertRegex(reference, r"^[^/@]+/[^@]+@v\d+$")
        renovate = json.loads((ROOT / "renovate.json").read_text())
        self.assertNotIn("helpers:pinGitHubActionDigests", renovate.get("extends", []))

    def test_entire_argo_hierarchy_uses_the_same_approved_branch(self):
        root = yaml.safe_load((ROOT / "bootstrap/root-app.yaml").read_text())
        revision = root["spec"]["source"]["targetRevision"]
        self.assertEqual(revision, "release")
        for path in [ROOT / "charts/master-app/values.yaml",
                     *sorted((ROOT / "charts/app-of-apps").glob("*/values.yaml"))]:
            with self.subTest(path=path):
                self.assertEqual(yaml.safe_load(path.read_text())["targetRevision"], revision)
