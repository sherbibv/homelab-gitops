"""Least-privilege render contracts without changing application data or discovery."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


def deployment(group, app):
    output = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", app,
         str(ROOT / "charts/apps" / group / app), "--namespace", group],
        capture_output=True, text=True, check=True,
    ).stdout
    return next(item for item in yaml.safe_load_all(output)
                if item and item["kind"] == "Deployment"
                and item["metadata"]["name"] == app)


class AppPrivilegeReductionTests(unittest.TestCase):
    def test_music_assistant_retains_only_airplay_low_port_capability(self):
        app = deployment("media-services", "music-assistant")
        pod = app["spec"]["template"]["spec"]
        container = pod["containers"][0]
        security = container["securityContext"]
        self.assertIs(security["privileged"], False)
        self.assertIs(security["allowPrivilegeEscalation"], False)
        self.assertEqual(security["capabilities"],
                         {"drop": ["ALL"], "add": ["NET_BIND_SERVICE"]})
        self.assertEqual(security["seccompProfile"], {"type": "RuntimeDefault"})
        self.assertIs(pod["hostNetwork"], True)
        self.assertEqual(pod["dnsPolicy"], "ClusterFirstWithHostNet")
        self.assertEqual(app["spec"]["strategy"], {"type": "Recreate"})
        self.assertEqual(container["volumeMounts"],
                         [{"name": "data", "mountPath": "/data"}])
        self.assertEqual(pod["volumes"],
                         [{"name": "data", "persistentVolumeClaim":
                           {"claimName": "music-assistant-data-pvc"}}])


if __name__ == "__main__":
    unittest.main()
