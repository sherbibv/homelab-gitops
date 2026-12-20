"""Optional namespace-scoped Vault wiring, disabled until an operator opts in."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")
GROUPS = ("core-services", "media-management", "media-services", "monitoring",
          "utility-services", "home-automation")


def render(group, *args):
    p = subprocess.run(
        [HELM, "template", "group", str(ROOT / "charts/app-of-apps" / group), *args],
        capture_output=True, text=True, check=True,
    )
    return [d for d in yaml.safe_load_all(p.stdout) if d]


class VaultWiringTest(unittest.TestCase):
    def test_vault_resources_follow_the_group_flag(self):
        """A group renders its namespace-scoped Vault identity only when its own
        values enable it. Groups opt in one at a time as their policy and role
        are created, so this asserts the flag, not a fixed list."""
        for group in GROUPS:
            with self.subTest(group=group):
                values = yaml.safe_load((ROOT / "charts/app-of-apps" / group / "values.yaml").read_text()) or {}
                enabled = bool((values.get("vaultAuth") or {}).get("enabled"))
                kinds = {d["kind"] for d in render(group)}
                rendered = bool(kinds & {"VaultAuth", "VaultConnection", "ServiceAccount"})
                self.assertEqual(rendered, enabled, f"{group}: vaultAuth.enabled={enabled} but rendered={rendered}")

    def test_opt_in_creates_namespace_scoped_vault_identity(self):
        # core-services is excluded: its Vault identity comes from the
        # vault-config service chart, not from the group chart.
        for group in [g for g in GROUPS if g != "core-services"]:
            with self.subTest(group=group):
                values = yaml.safe_load((ROOT / "charts/app-of-apps" / group / "values.yaml").read_text()) or {}
                namespace = values["namespace"]
                docs = render(group, "--set", "vaultAuth.enabled=true")
                resources = {d["kind"]: d for d in docs}
                self.assertEqual(resources["VaultAuth"]["metadata"]["namespace"], namespace)
                self.assertEqual(resources["VaultConnection"]["metadata"]["namespace"], namespace)
                self.assertEqual(resources["ServiceAccount"]["metadata"]["name"], f"{namespace}-sa")
                self.assertNotIn("audiences", resources["VaultAuth"]["spec"]["kubernetes"])
                binding = next(d for d in docs if d["kind"] == "ClusterRoleBinding")
                self.assertEqual(binding["subjects"][0]["name"], f"{namespace}-sa")
                self.assertNotIn("Secret", resources)


if __name__ == "__main__":
    unittest.main()
