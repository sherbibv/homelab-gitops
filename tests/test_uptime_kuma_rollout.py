"""Guard single-writer rollout of Uptime Kuma's persistent database."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class UptimeKumaRolloutTest(unittest.TestCase):
    def test_deployment_recreates_one_replica_with_persistent_data(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "uptime-kuma",
             str(ROOT / "charts/apps/utility-services/uptime-kuma"),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        deployment = next(doc for doc in yaml.safe_load_all(output)
                          if doc and doc.get("kind") == "Deployment"
                          and doc["metadata"]["name"] == "uptime-kuma")
        self.assertEqual(deployment["spec"]["replicas"], 1)
        self.assertEqual(deployment["spec"].get("strategy", {}).get("type"), "Recreate")
        volumes = deployment["spec"]["template"]["spec"]["volumes"]
        self.assertTrue(any(v.get("persistentVolumeClaim", {}).get("claimName") == "uptime-kuma-config-pvc"
                            for v in volumes))


if __name__ == "__main__":
    unittest.main()
