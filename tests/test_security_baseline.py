import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")
WORKLOAD_KINDS = {"Deployment", "DaemonSet", "StatefulSet"}
# The pgadmin image entrypoint invokes sudo to prepare its config; no_new_privs
# (allowPrivilegeEscalation: false) prevents it from starting.
SECURITY_BASELINE_EXCEPTIONS = {"core-services/pgadmin"}


class SecurityBaselineTest(unittest.TestCase):
    def test_custom_charts_apply_container_security_baseline(self):
        checked = 0
        for chart in sorted((ROOT / "charts/apps").glob("*/*")):
            chart_yaml = chart / "Chart.yaml"
            if not chart_yaml.is_file():
                continue
            if (yaml.safe_load(chart_yaml.read_text()) or {}).get("dependencies"):
                continue
            if str(chart.relative_to(ROOT / "charts/apps")) in SECURITY_BASELINE_EXCEPTIONS:
                continue
            result = subprocess.run(
                [HELM, "template", "baseline", str(chart), "--namespace", chart.parent.name],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, f"render failed: {chart}")
            for doc in yaml.safe_load_all(result.stdout):
                if not isinstance(doc, dict) or doc.get("kind") not in WORKLOAD_KINDS:
                    continue
                spec = doc["spec"]["template"]["spec"]
                for field in ("initContainers", "containers"):
                    for container in spec.get(field, []) or []:
                        with self.subTest(chart=str(chart), kind=doc["kind"], container=container["name"]):
                            sc = container.get("securityContext", {}) or {}
                            self.assertIs(sc.get("privileged"), False)
                            self.assertIs(sc.get("allowPrivilegeEscalation"), False)
                            self.assertEqual((sc.get("seccompProfile") or {}).get("type"), "RuntimeDefault")
                            checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
