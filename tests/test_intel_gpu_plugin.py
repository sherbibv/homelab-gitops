"""Render contracts for the constrained, shared Intel GPU device plugin."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/core-services/intel-gpu-plugin"
VALUES = yaml.safe_load((CHART / "values.yaml").read_text())
PARENT = ROOT / "charts/app-of-apps/core-services"
HELM = os.environ.get("HELM", "helm")


class IntelGpuPluginTest(unittest.TestCase):
    def render(self, chart=CHART, *overrides):
        result = subprocess.run(
            [HELM, "template", "intel-gpu-plugin", str(chart),
             "--namespace", "core-services", *overrides],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return [doc for doc in yaml.safe_load_all(result.stdout) if doc]

    def test_default_daemonset_registers_three_shares_on_amd64_node(self):
        docs = self.render()
        self.assertEqual([doc["kind"] for doc in docs], ["DaemonSet"])
        ds = docs[0]
        self.assertEqual(ds["metadata"]["name"], "intel-gpu-plugin")
        self.assertEqual(ds["metadata"]["namespace"], "core-services")
        self.assertEqual(ds["spec"]["selector"]["matchLabels"],
                         ds["spec"]["template"]["metadata"]["labels"])
        self.assertEqual(ds["spec"]["updateStrategy"], {
            "type": "RollingUpdate", "rollingUpdate": {"maxSurge": 0, "maxUnavailable": 1}})
        pod = ds["spec"]["template"]["spec"]
        self.assertEqual(pod["nodeSelector"], {"kubernetes.io/arch": "amd64"})
        self.assertEqual(len(pod["containers"]), 1)
        container = pod["containers"][0]
        self.assertEqual(container["name"], "intel-gpu-plugin")
        self.assertEqual(container["image"], VALUES["image"])
        self.assertEqual(container["imagePullPolicy"], "IfNotPresent")
        self.assertEqual(container["args"], ["-shared-dev-num=3", "-allow-ids=0x3e92"])
        self.assertEqual(container["env"], [
            {"name": "NODE_NAME", "valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}},
            {"name": "HOST_IP", "valueFrom": {"fieldRef": {"fieldPath": "status.hostIP"}}},
        ])
        self.assertEqual(container["resources"], {
            "requests": {"cpu": "40m", "memory": "45Mi"},
            "limits": {"cpu": "100m", "memory": "90Mi"}})

    def test_security_and_host_access_are_limited_to_device_registration(self):
        ds = self.render()[0]
        pod = ds["spec"]["template"]["spec"]
        self.assertIs(pod.get("automountServiceAccountToken"), False)
        self.assertNotIn("serviceAccountName", pod)
        self.assertNotIn("hostNetwork", pod)
        self.assertNotIn("hostPID", pod)
        self.assertNotIn("hostIPC", pod)
        container = pod["containers"][0]
        self.assertEqual(container.get("securityContext"), {
            "privileged": False, "readOnlyRootFilesystem": True,
            "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]},
            "seccompProfile": {"type": "RuntimeDefault"},
            "seLinuxOptions": {"type": "container_device_plugin_t"},
        })
        expected = {
            "devfs": ("/dev/dri", "Directory", True),
            "sysfsdrm": ("/sys/class/drm", "Directory", True),
            "kubeletsockets": ("/var/lib/kubelet/device-plugins", "Directory", False),
            "cdipath": ("/var/run/cdi", "DirectoryOrCreate", False),
        }
        self.assertEqual({v["name"]: v["hostPath"] for v in pod["volumes"]}, {
            name: {"path": path, "type": kind}
            for name, (path, kind, _) in expected.items()})
        self.assertEqual({m["name"]: (m["mountPath"], m.get("readOnly", False))
                          for m in container["volumeMounts"]}, {
            name: (path, read_only) for name, (path, _, read_only) in expected.items()})

    def test_parent_application_uses_only_the_canonical_enabled_path_entry(self):
        values = yaml.safe_load((PARENT / "values.yaml").read_text())
        self.assertEqual(values.get("intelGpuPlugin"), {
            "enabled": True, "path": "charts/apps/core-services/intel-gpu-plugin"})
        apps = {doc["metadata"]["name"]: doc for doc in self.render(PARENT)}
        self.assertIn("intel-gpu-plugin", apps)
        self.assertEqual(apps["intel-gpu-plugin"], {
            "apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
            "metadata": {"name": "intel-gpu-plugin", "namespace": values["argocdNamespace"],
                         "finalizers": ["resources-finalizer.argocd.argoproj.io"]},
            "spec": {
                "project": values["project"],
                "destination": {"namespace": "core-services", "server": values["server"]},
                "source": {"repoURL": values["repoUrl"], "targetRevision": values["targetRevision"],
                           "path": values["intelGpuPlugin"]["path"]},
                "syncPolicy": {"automated": {"prune": values["syncPolicy"]["automated"]["prune"]}},
            },
        })
        disabled = {doc["metadata"]["name"] for doc in self.render(
            PARENT, "--set", "intelGpuPlugin.enabled=false")}
        self.assertEqual(disabled, set(apps) - {"intel-gpu-plugin"})


if __name__ == "__main__":
    unittest.main()
