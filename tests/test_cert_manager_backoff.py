import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/core-services/cert-manager"
HELM = os.environ.get("HELM", "helm")


class CertManagerBackoffTest(unittest.TestCase):
    def test_controller_retries_failed_issuance_after_five_minutes(self):
        values = yaml.safe_load((CHART / "values.yaml").read_text())
        flag = "--certificate-request-minimum-backoff-duration=5m"
        self.assertIn(flag, values["cert-manager"]["extraArgs"])
        result = subprocess.run(
            [HELM, "template", "cert-manager", str(CHART), "--namespace", "core-services"],
            capture_output=True, text=True, check=True,
        )
        deployment = next(
            doc for doc in yaml.safe_load_all(result.stdout)
            if isinstance(doc, dict) and doc.get("kind") == "Deployment"
            and doc["metadata"]["name"] == "cert-manager"
        )
        args = deployment["spec"]["template"]["spec"]["containers"][0]["args"]
        self.assertIn(flag, args)


if __name__ == "__main__":
    unittest.main()
