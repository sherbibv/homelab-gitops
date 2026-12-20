"""PairDrop was the first parallel migration. It is now a normal app (automated sync),
but its shape stays pinned: stateless, ClusterIP, and routed only through the ALM IngressRequest."""
import os
import subprocess
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")


def render(chart, *args, release="test"):
    p = subprocess.run([HELM, "template", release, str(ROOT / chart), "--namespace", "utility-services", *args],
                       check=True, text=True, capture_output=True)
    return [d for d in yaml.safe_load_all(p.stdout) if d]



def repo(image):
    """Compare image repositories only; tags are managed by Renovate."""
    return image.split("@")[0].rsplit(":", 1)[0]

class PairDropTest(unittest.TestCase):
    def test_registered_app_targets_release_and_automated_sync(self):
        docs = render("charts/app-of-apps/utility-services")
        app = next(d for d in docs if d["metadata"]["name"] == "pairdrop")
        self.assertEqual(app["spec"]["source"]["targetRevision"], "release")
        self.assertEqual(app["spec"]["source"]["path"], "charts/apps/utility-services/pairdrop")
        self.assertNotIn("helm", app["spec"]["source"])
        self.assertEqual(app["spec"]["syncPolicy"]["automated"], {"prune": True})

    def test_parallel_deployment_is_stateless_internal_and_matches_live(self):
        docs = render("charts/apps/utility-services/pairdrop", "--set", "enabled=true", release="pairdrop")
        d = next(d for d in docs if d["kind"] == "Deployment")
        pod = d["spec"]["template"]["spec"]
        c = pod["containers"][0]
        self.assertEqual(repo(c["image"]), repo("linuxserver/pairdrop:1.11.3"))
        env = {x["name"]: x.get("value") for x in c["env"]}
        self.assertEqual(env["TZ"], "S<TIMEZONE)")
        self.assertEqual(env["PUID"], "1000")
        self.assertEqual(env["PGID"], "1000")
        for k in ("RATE_LIMIT", "WS_FALLBACK", "DEBUG_MODE"):
            self.assertEqual(env[k], "false")
        self.assertFalse(pod.get("volumes"))
        # routing goes through the ALM controller (IngressRequest -> IngressRoute); the chart
        # must never emit a raw Ingress/IngressRoute, and PairDrop stays stateless
        self.assertFalse(any(x["kind"] in ("Ingress", "IngressRoute", "PersistentVolumeClaim") for x in docs))
        req = next(x for x in docs if x["kind"] == "IngressRequest")
        self.assertEqual(req["metadata"]["name"], "pairdrop")
        self.assertEqual(req["spec"]["subdomain"], "pairdrop")
        self.assertEqual(req["spec"]["servicePort"], "http")
        svc = next(x for x in docs if x["kind"] == "Service")
        self.assertEqual(svc["spec"].get("type", "ClusterIP"), "ClusterIP")


if __name__ == "__main__":
    unittest.main()
