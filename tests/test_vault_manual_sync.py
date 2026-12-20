"""Vault is stateful and critical: a commit must not deploy it unattended."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")


class VaultManualSyncTest(unittest.TestCase):
    def test_vault_app_stays_manual_sync(self):
        p = subprocess.run(
            [HELM, "template", "test", str(ROOT / "charts/app-of-apps/core-services")],
            check=True, text=True, capture_output=True,
        )
        docs = [d for d in yaml.safe_load_all(p.stdout) if d]
        app = next(d for d in docs if d["metadata"]["name"] == "vault")
        self.assertEqual(app["spec"]["source"]["targetRevision"], "release")
        self.assertEqual(app["spec"]["source"]["path"], "charts/apps/core-services/vault")
        self.assertNotIn("automated", app["spec"].get("syncPolicy", {}))


if __name__ == "__main__":
    unittest.main()
