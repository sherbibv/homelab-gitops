"""Root chart registers every service group, including the split media and home-automation groups."""
import os
import subprocess
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]

# Group Application name -> destination namespace. They match today except for the
# monitoring group, whose namespace was renamed to `monitoring-services` while the
# Application kept its original name.
GROUPS = (
    ("core-services", "core-services"),
    ("utility-services", "utility-services"),
    ("media-management", "media-management"),
    ("media-services", "media-services"),
    ("home-automation", "home-automation"),
    ("monitoring", "monitoring-services"),
)
CHART = ROOT / "charts/master-app"


def render(*flags):
    p = subprocess.run([os.environ.get("HELM", "helm"), "template", "root", str(CHART),
                        "--namespace", "argocd", *flags],
                       capture_output=True, text=True, check=True)
    return [d for d in yaml.safe_load_all(p.stdout) if d]


class MasterNetworkGroupTest(unittest.TestCase):
    def test_group_is_registered_with_master(self):
        apps = [d["metadata"]["name"] for d in render() if d["kind"] == "Application"]
        self.assertNotIn("network-services", apps)
        for group in ("core-services", "media-management", "media-services", "home-automation"):
            self.assertIn(group, apps)

    def test_groups_have_destinations_and_projects(self):
        documents = render()
        apps = {d["metadata"]["name"]: d for d in documents if d["kind"] == "Application"}
        rendered = []
        for group, namespace in GROUPS:
            if group not in apps:
                # a group may legitimately be absent: only monitoring is switched
                # off today, so anything else missing is a real regression
                self.assertIn(group, {"monitoring"},
                              f"{group} is not rendered but is not a known disabled group")
                continue
            rendered.append((group, namespace))
            with self.subTest(group=group):
                self.assertEqual(apps[group]["spec"]["destination"]["namespace"], namespace)
                self.assertEqual(apps[group]["spec"]["source"]["path"], f"charts/app-of-apps/{group}")
        project = next(d for d in documents if d["kind"] == "AppProject")
        destinations = [d["namespace"] for d in project["spec"]["destinations"]]
        for _, namespace in rendered:
            self.assertIn(namespace, destinations)



if __name__ == "__main__":
    unittest.main()
