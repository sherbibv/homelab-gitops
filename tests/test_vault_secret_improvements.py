import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "charts/apps"
HELM = os.environ.get("HELM", "helm")

EXPECTED_TARGETS = {
    "core-services/argocd": [("Deployment", "argocd-server")],
    "core-services/authentik": [("Deployment", "authentik-postgresql"), ("Deployment", "authentik-server"), ("Deployment", "authentik-worker")],
    "core-services/crowdsec-ui": [("Deployment", "crowdsec-web-ui")],
    "core-services/crowdsec": [("DaemonSet", "crowdsec-agent")],
    "core-services/external-services": [("Deployment", "external-endpoint-sync")],
    "core-services/pgadmin": [("Deployment", "pgadmin")],
    "core-services/vault-config": [],
    "home-automation/frigate": [("Deployment", "frigate")],
    "media-management/plex-auto-languages": [("Deployment", "plex-auto-languages")],
    "media-management/profilarr": [("Deployment", "profilarr")],
    "monitoring/grafana": [("Deployment", "grafana")],
    "utility-services/hermes-chromium": [("Deployment", "hermes-chromium")],
    "utility-services/homepage": [("Deployment", "homepage")],
    "utility-services/paperless-ngx": [("Deployment", "paperless-ngx"), ("Deployment", "postgres-paperless-ngx")],
    "utility-services/speedtest-tracker": [("Deployment", "speedtest-tracker"), ("Deployment", "mariadb-speedtest-tracker")],
}


def render(rel):
    chart = APPS / rel
    result = subprocess.run(
        [HELM, "template", chart.name, str(chart), "--namespace", chart.parent.name],
        capture_output=True, text=True, check=True,
    )
    return [d for d in yaml.safe_load_all(result.stdout) if isinstance(d, dict)]


class VaultSecretImprovementsTest(unittest.TestCase):
    def test_vault_static_secrets_exclude_raw_and_target_consumers(self):
        for rel, expected in EXPECTED_TARGETS.items():
            with self.subTest(chart=rel):
                docs = render(rel)
                vss = [d for d in docs if d.get("kind") == "VaultStaticSecret"]
                self.assertTrue(vss)
                targets = sorted(
                    (t["kind"], t["name"])
                    for d in vss for t in (d["spec"].get("rolloutRestartTargets") or [])
                )
                self.assertEqual(targets, sorted(expected))
                for d in vss:
                    self.assertIs(
                        (d["spec"].get("destination", {}).get("transformation") or {}).get("excludeRaw"),
                        True,
                        d["metadata"]["name"],
                    )

    def test_authentik_uses_postgres_secret_for_db_credentials(self):
        docs = render("core-services/authentik")
        server = next(d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"] == "authentik-server")
        env = {e["name"]: e for e in server["spec"]["template"]["spec"]["containers"][0]["env"]}
        for name, key in (("AUTHENTIK_POSTGRESQL__USER", "POSTGRES_USER"),
                          ("AUTHENTIK_POSTGRESQL__PASSWORD", "POSTGRES_PASSWORD")):
            ref = env[name]["valueFrom"]["secretKeyRef"]
            self.assertEqual(ref, {"key": key, "name": "authentik-postgresql-vault"})

    def test_paperless_uses_postgres_secret_for_db_password(self):
        docs = render("utility-services/paperless-ngx")
        app = next(d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"] == "paperless-ngx")
        env = {e["name"]: e for e in app["spec"]["template"]["spec"]["containers"][0]["env"]}
        self.assertEqual(env["PAPERLESS_DBPASS"]["valueFrom"]["secretKeyRef"],
                         {"key": "POSTGRES_PASSWORD", "name": "postgres-paperless-ngx-vault"})


if __name__ == "__main__":
    unittest.main()
