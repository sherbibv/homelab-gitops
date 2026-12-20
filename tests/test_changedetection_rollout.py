"""Guard single-writer rollout of ChangeDetection's datastore."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]



def repo(image):
    """Compare image repositories only; tags are managed by Renovate."""
    return image.split("@")[0].rsplit(":", 1)[0]

class ChangeDetectionRolloutTest(unittest.TestCase):
    def test_deployment_recreates_one_replica_with_persistent_data(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "changedetection",
             str(ROOT / "charts/apps/utility-services/changedetection"),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        deployment = next(doc for doc in yaml.safe_load_all(output)
                          if doc and doc.get("kind") == "Deployment"
                          and doc["metadata"]["name"] == "changedetection")
        self.assertEqual(deployment["spec"]["replicas"], 1)
        self.assertEqual(deployment["spec"].get("strategy", {}).get("type"), "Recreate")
        pod = deployment["spec"]["template"]["spec"]
        self.assertTrue(any(v.get("persistentVolumeClaim", {}).get("claimName") == "changedetection-config-pvc"
                            for v in pod["volumes"]))
        container = next(c for c in pod["containers"] if c["name"] == "changedetection")
        self.assertTrue(any(m["mountPath"] == "/config" for m in container["volumeMounts"]))
        self.assertEqual(repo(container["image"]), repo("linuxserver/changedetection.io:0.71.1"))
        env = {entry["name"]: entry.get("value") for entry in container["env"]}
        self.assertEqual(env["PUID"], "1000")
        self.assertEqual(env["PGID"], "1000")
        self.assertEqual(env["TZ"], "Europe/Bucharest")
        self.assertEqual(env["LC_ALL"], "en_US.UTF-8")


if __name__ == "__main__":
    unittest.main()
