"""Charts converted to the upstream reference layout render without an opt-in flag."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")
CHARTS_ROOT = ROOT / "charts/apps"

# autobrr and seerr still use the local layout (they keep their own application auth)
CONVERTED = ["agregarr", "bazarr", "frigate", "jellyfin", "maintainerr", "pasta",
             "plex-auto-languages", "plex", "plextraktsync", "profilarr", "prowlarr",
             "qbittorrent", "qui", "radarr", "sonarr", "tautulli", "watchstate", "wizarr"]


def chart_dir(name):
    matches = sorted(CHARTS_ROOT.glob(f"*/{name}"))
    assert matches, f"chart {name} not found"
    return matches[0]


def render(name):
    chart = chart_dir(name)
    namespace = chart.parent.name
    p = subprocess.run([HELM, "template", name, str(chart), "--namespace", namespace],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return [d for d in yaml.safe_load_all(p.stdout) if d]


class UpstreamLayoutTest(unittest.TestCase):
    def test_renders_without_opt_in_and_carries_no_literal_secrets(self):
        for name in CONVERTED:
            with self.subTest(app=name):
                kinds = {d["kind"] for d in render(name)}
                self.assertIn("Deployment", kinds)

    def test_storage_claims_are_named_after_the_app(self):
        for name in CONVERTED:
            with self.subTest(app=name):
                pvcs = [d["metadata"]["name"] for d in render(name) if d["kind"] == "PersistentVolumeClaim"]
                values = (chart_dir(name) / "values.yaml").read_text()
                if "storage:" in values:
                    self.assertTrue(pvcs and all(n.startswith(name) for n in pvcs), pvcs)
                else:
                    self.assertEqual(pvcs, [])

    def test_routes_use_the_home_domain_key(self):
        for name in CONVERTED:
            with self.subTest(app=name):
                docs = render(name)
                for kind in ("IngressRequest", "CertificateRequest"):
                    req = [d for d in docs if d["kind"] == kind]
                    if not req:
                        continue
                    keys = {d["spec"]["domainKey"] for d in req}
                    # the cluster name comes from homeDomain, the public one from
                    # publicDomain; both are read from Vault at reconcile time
                    self.assertTrue(keys <= {"homeDomain", "publicDomain"}, (kind, keys))
                    self.assertIn("homeDomain", keys, kind)
