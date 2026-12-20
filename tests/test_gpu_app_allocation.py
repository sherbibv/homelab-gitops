"""GPU access must be allocated, not obtained through privileged host-device access."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


def render(group, app, extra=()):
    output = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", app,
         str(ROOT / "charts/apps" / group / app), "--namespace", group, *extra],
        capture_output=True, text=True, check=True,
    ).stdout
    return next(x for x in yaml.safe_load_all(output)
                if x and x["kind"] == "Deployment" and x["metadata"]["name"] == app)


class GpuAppAllocationTests(unittest.TestCase):
    def assert_allocated_gpu(self, group, app):
        d = render(group, app)
        pod = d["spec"]["template"]["spec"]
        c = next(x for x in pod["containers"] if x["name"] == app)
        self.assertIs(c["securityContext"]["privileged"], False)
        self.assertIs(c["securityContext"]["allowPrivilegeEscalation"], False)
        self.assertEqual(c["securityContext"]["seccompProfile"], {"type": "RuntimeDefault"})
        self.assertEqual(pod["securityContext"]["supplementalGroups"], [44, 992])
        self.assertEqual(c["resources"]["requests"]["gpu.intel.com/i915"], 1)
        self.assertEqual(c["resources"]["limits"]["gpu.intel.com/i915"], 1)
        self.assertEqual(d["spec"]["strategy"]["type"], "Recreate")
        self.assertIsNone(d["spec"]["strategy"].get("rollingUpdate"))
        self.assertFalse(any(x.get("hostPath", {}).get("path") == "/dev/dri"
                             for x in pod.get("volumes", [])))
        self.assertFalse(any(x["mountPath"] == "/dev/dri" for x in c.get("volumeMounts", [])))
        return d, pod, c

    def test_jellyfin_uses_allocated_gpu_and_preserves_memory_limit(self):
        _, _, c = self.assert_allocated_gpu("media-services", "jellyfin")
        values = yaml.safe_load((ROOT / "charts/apps/media-services/jellyfin/values.yaml").read_text())
        self.assertEqual(c["resources"]["limits"]["memory"], values["resources"]["limits"]["memory"])

    def test_plex_uses_allocated_gpu_and_preserves_cpu_limits(self):
        _, _, c = self.assert_allocated_gpu("media-services", "plex")
        values = yaml.safe_load((ROOT / "charts/apps/media-services/plex/values.yaml").read_text())
        self.assertEqual(c["resources"]["requests"]["cpu"], str(values["resources"]["requests"]["cpu"]))
        self.assertEqual(c["resources"]["limits"]["cpu"], str(values["resources"]["limits"]["cpu"]))

    def test_frigate_gpu_toggle_preserves_network_and_seed_container(self):
        _, pod, _ = self.assert_allocated_gpu("home-automation", "frigate")
        self.assertIs(pod["hostNetwork"], True)
        self.assertEqual(pod["dnsPolicy"], "ClusterFirstWithHostNet")
        # the media guard runs first, so find the seeder by name
        seed = next(c for c in pod["initContainers"] if c["name"] == "seed-config")
        self.assertNotIn("resources", seed)
        disabled = render("home-automation", "frigate", ("--set", "gpu=false"))
        disabled_pod = disabled["spec"]["template"]["spec"]
        disabled_container = disabled_pod["containers"][0]
        self.assertIs(disabled_container["securityContext"]["privileged"], False)
        self.assertNotIn("resources", disabled_container)
        self.assertNotIn("securityContext", disabled_pod)
        self.assertFalse(any(x.get("hostPath", {}).get("path") == "/dev/dri"
                             for x in disabled_pod["volumes"]))


if __name__ == "__main__":
    unittest.main()
