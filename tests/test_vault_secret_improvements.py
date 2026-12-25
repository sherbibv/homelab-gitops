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
        container = server["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e for e in container["env"]}
        self.assertEqual(env["AUTHENTIK_POSTGRESQL__USER"]["valueFrom"]["secretKeyRef"],
                         {"key": "POSTGRES_USER", "name": "authentik-postgresql-vault"})
        # The password is read from a mounted file rather than exposed in the environment.
        self.assertEqual(env["AUTHENTIK_POSTGRESQL__PASSWORD"]["value"],
                         "file:///run/secrets/authentik-postgresql/POSTGRES_PASSWORD")
        self.assertNotIn("valueFrom", env["AUTHENTIK_POSTGRESQL__PASSWORD"])
        mounts = {m["name"]: m["mountPath"] for m in container["volumeMounts"]}
        self.assertEqual(mounts["authentik-postgresql-secrets"], "/run/secrets/authentik-postgresql")

    def test_paperless_uses_postgres_secret_for_db_password(self):
        docs = render("utility-services/paperless-ngx")
        app = next(d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"] == "paperless-ngx")
        container = app["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e for e in container["env"]}
        self.assertEqual(env["PAPERLESS_DBPASS_FILE"]["value"],
                         "/run/secrets/postgres-paperless-ngx/POSTGRES_PASSWORD")
        self.assertNotIn("PAPERLESS_DBPASS", env)
        volumes = {v["name"]: v for v in app["spec"]["template"]["spec"]["volumes"]}
        self.assertEqual(volumes["paperless-postgres-secrets"]["secret"]["secretName"],
                         "postgres-paperless-ngx-vault")


    def test_pgadmin_reads_password_from_file(self):
        docs = render("core-services/pgadmin")
        app = next(d for d in docs if d.get("kind") == "Deployment" and d["metadata"]["name"] == "pgadmin")
        container = app["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e for e in container["env"]}
        self.assertEqual(env["PGADMIN_DEFAULT_PASSWORD_FILE"]["value"],
                         "/run/secrets/pgadmin/PGADMIN_DEFAULT_PASSWORD")
        self.assertNotIn("PGADMIN_DEFAULT_PASSWORD", env)
        mounts = {m["name"]: m["mountPath"] for m in container["volumeMounts"]}
        self.assertEqual(mounts["secrets"], "/run/secrets/pgadmin")


if __name__ == "__main__":
    unittest.main()
