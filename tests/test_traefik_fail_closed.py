"""Security behavior of the rendered ingress controller."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class TraefikFailClosedTests(unittest.TestCase):
    def test_controller_refuses_to_start_without_all_plugins(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "traefik",
             str(ROOT / "charts/apps/core-services/traefik"),
             "--namespace", "core-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        objects = [item for item in yaml.safe_load_all(output) if item]
        deployment = next(item for item in objects if item["kind"] == "Deployment")
        container = next(item for item in deployment["spec"]["template"]["spec"]["containers"]
                         if item["name"] == "traefik")
        flags = [arg for arg in container["args"]
                 if arg.lower().startswith("--experimental.abortonpluginfailure")]
        self.assertEqual(flags, ["--experimental.abortonpluginfailure=true"])


if __name__ == "__main__":
    unittest.main()
