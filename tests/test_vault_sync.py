import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")
CHART = ROOT / "charts/apps/core-services/vault-sync"


def render(*extra):
    result = subprocess.run(
        [HELM, "template", "vault-sync", str(CHART), "--namespace", "core-services", *extra],
        text=True, capture_output=True,
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return [d for d in yaml.safe_load_all(result.stdout) if d]


class VaultSyncChartTest(unittest.TestCase):
    def test_deployment_uses_read_only_non_root_pod_with_op_sidecar_init(self):
        docs = render()
        deployment = next(d for d in docs if d["kind"] == "Deployment")
        pod = deployment["spec"]["template"]["spec"]
        self.assertTrue(pod["automountServiceAccountToken"])
        self.assertEqual(pod["serviceAccountName"], "vault-sync")
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertEqual(pod["securityContext"]["seccompProfile"]["type"], "RuntimeDefault")
        init = pod["initContainers"][0]
        self.assertEqual(init["name"], "fetch-op")
        self.assertIn("/usr/local/bin/op", " ".join(init["command"]))
        self.assertTrue(init["securityContext"]["readOnlyRootFilesystem"])
        container = next(c for c in pod["containers"] if c["name"] == "vault-sync")
        self.assertEqual(container["image"], "python:3.12-slim")
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
        self.assertIn("startupProbe", container)
        self.assertIn("readinessProbe", container)
        self.assertIn("livenessProbe", container)
        env = {e["name"]: e for e in container["env"]}
        self.assertEqual(env["SYNC_INTERVAL"]["value"], "3600")
        self.assertEqual(env["ONEPASSWORD_VAULT"]["value"], "homelab")
        self.assertEqual(env["OP_CLI_PATH"]["value"], "/opt/op/op")
        token = env["OP_SERVICE_ACCOUNT_TOKEN"]["valueFrom"]["secretKeyRef"]
        self.assertEqual((token["name"], token["key"]), ("onepassword-sa-token-write", "token"))
        for entry in container["env"]:
            self.assertNotIn("ops_", str(entry.get("value", "")))

    def test_configmap_ships_the_sync_script(self):
        docs = render()
        cm = next(d for d in docs if d["kind"] == "ConfigMap")
        script = cm["data"]["vault_sync.py"]
        self.assertIn("vault-sync", script)
        self.assertIn("--archive", script)
        self.assertIn("SYNC_MODE", script)
        self.assertIn("restore", script)

    def test_restore_job_is_opt_in(self):
        self.assertFalse(any(d["kind"] == "Job" for d in render()))
        docs = render("--set", "restore.enabled=true")
        job = next(d for d in docs if d["kind"] == "Job")
        pod = job["spec"]["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        container = pod["containers"][0]
        mode = {e["name"]: e for e in container["env"]}["SYNC_MODE"]
        self.assertEqual(mode["value"], "restore")

    def test_app_of_apps_registers_vault_sync(self):
        result = subprocess.run(
            [HELM, "template", "core-services", str(ROOT / "charts/app-of-apps/core-services"),
             "--set", "repoUrl=https://example.invalid/repo.git", "--set", "targetRevision=release"],
            text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        apps = [d for d in yaml.safe_load_all(result.stdout) if d and d.get("kind") == "Application"]
        app = next(a for a in apps if a["metadata"]["name"] == "vault-sync")
        self.assertEqual(app["spec"]["source"]["path"], "charts/apps/core-services/vault-sync")


if __name__ == "__main__":
    unittest.main()
