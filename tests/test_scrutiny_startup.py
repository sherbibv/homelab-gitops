import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/utility-services/scrutiny"
HELM = os.environ.get("HELM", "helm")


class ScrutinyStartupTest(unittest.TestCase):
    def test_scrutiny_waits_for_influxdb_health(self):
        result = subprocess.run(
            [HELM, "template", "scrutiny", str(CHART), "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        )
        deployment = next(
            doc for doc in yaml.safe_load_all(result.stdout)
            if isinstance(doc, dict) and doc.get("kind") == "Deployment"
            and doc["metadata"]["name"] == "scrutiny"
        )
        init = deployment["spec"]["template"]["spec"].get("initContainers", [])
        wait = next((c for c in init if c["name"] == "wait-for-influxdb"), None)
        self.assertIsNotNone(wait, "scrutiny must wait for influxdb before starting")
        command = " ".join(wait.get("command", []) + wait.get("args", []))
        self.assertIn("http://influxdb-scrutiny:8086/health", command)


if __name__ == "__main__":
    unittest.main()
