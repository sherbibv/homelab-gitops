"""Render contracts for existing application settings."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("utility-services/standalone-chromium", "standalone-chromium", "selenium/standalone-chromium:4.54.0", "/dev/shm"),
    ("core-services/pgadmin", "pgadmin", "dpage/pgadmin4:9.19", "/var/lib/pgadmin"),
    ("utility-services/speedtest-tracker", "speedtest-tracker", "linuxserver/speedtest-tracker:1.15.3", "/config"),
    ("utility-services/speedtest-tracker", "mariadb-speedtest-tracker", "mariadb:13.1.2", "/var/lib/mysql"),
    ("utility-services/uptime-kuma", "uptime-kuma", "louislam/uptime-kuma:2.5.13", "/app/data"),
    ("media-services/music-assistant", "music-assistant", "ghcr.io/music-assistant/server:2.10.15", "/data"),
]

class ExistingAppParityTest(unittest.TestCase):
    def test_default_images_and_timezones_preserve_c7e3686(self):
        for chart, name, image, _ in CASES:
            with self.subTest(name=name):
                # the release name is the Application name, which is what names the objects
                output = subprocess.run([os.environ.get("HELM", "helm"), "template", chart.split("/")[-1],
                                         str(ROOT / "charts/apps" / chart)], check=True, capture_output=True, text=True).stdout
                d = next(x for x in yaml.safe_load_all(output) if x and x.get("kind") == "Deployment" and x["metadata"]["name"] == name)
                container = d["spec"]["template"]["spec"]["containers"][0]
                # tags are managed by Renovate; the contract is the image repository
                self.assertEqual(container["image"].split("@")[0].rsplit(":", 1)[0], image.rsplit(":", 1)[0])
                if name == "speedtest-tracker":
                    env = {e["name"]: e.get("value") for e in container["env"]}
                    self.assertEqual(env["APP_TIMEZONE"], "UTC")
                    self.assertEqual(env["DISPLAY_TIMEZONE"], "UTC")

    def test_speedtest_database_and_schedule_match_live_configuration(self):
        chart = ROOT / "charts/apps/utility-services/speedtest-tracker"
        self.assertTrue((chart / "migration-values.yaml").is_file())
        output = subprocess.run([os.environ.get("HELM", "helm"), "template", chart.name, str(chart),
                                 "-f", str(chart / "migration-values.yaml")], check=True, capture_output=True, text=True).stdout
        deployments = {d["metadata"]["name"]: d for d in yaml.safe_load_all(output) if d and d.get("kind") == "Deployment"}
        def env(name):
            c = deployments[name]["spec"]["template"]["spec"]["containers"][0]
            return {item["name"]: item for item in c["env"]}
        app = env("speedtest-tracker")
        for name, value in {"DB_CONNECTION": "mysql", "DB_HOST": "mariadb-speedtest-tracker", "DB_PORT": "3306", "DB_DATABASE": "speedtest_tracker", "APP_TIMEZONE": "Europe/Bucharest", "DISPLAY_TIMEZONE": "Europe/Bucharest", "SPEEDTEST_SCHEDULE": "0 * * * *"}.items():
            self.assertEqual(app[name]["value"], value)
        self.assertIn("secretKeyRef", app["DB_USERNAME"]["valueFrom"])
        # linuxserver images load FILE__<VAR> from a mounted secret file.
        self.assertEqual(app["FILE__DB_PASSWORD"]["value"], "/run/secrets/speedtest-tracker/database-password")
        self.assertEqual(app["FILE__APP_KEY"]["value"], "/run/secrets/speedtest-tracker/app-key")
        self.assertNotIn("DB_PASSWORD", app)
        self.assertNotIn("APP_KEY", app)
        db = env("mariadb-speedtest-tracker")
        self.assertEqual(db["MARIADB_DATABASE"]["value"], "speedtest_tracker")
        self.assertIn("secretKeyRef", db["MARIADB_USER"]["valueFrom"])
        self.assertEqual(db["MARIADB_PASSWORD_FILE"]["value"], "/run/secrets/mariadb/database-password")
        self.assertNotIn("MARIADB_PASSWORD", db)

    def test_running_images_and_data_mounts(self):
        for chart, name, image, mount in CASES:
            with self.subTest(name=name):
                chart_path = ROOT / "charts/apps" / chart
                self.assertTrue((chart_path / "migration-values.yaml").is_file())
                output = subprocess.run([os.environ.get("HELM", "helm"), "template", chart.split("/")[-1], str(chart_path),
                                         "-f", str(chart_path / "migration-values.yaml"), "--namespace", chart.split('/')[0]],
                                        check=True, capture_output=True, text=True).stdout
                deployment = next(x for x in yaml.safe_load_all(output) if x and x.get("kind") == "Deployment" and x["metadata"]["name"] == name)
                pod = deployment["spec"]["template"]["spec"]
                container = pod["containers"][0]
                self.assertEqual(container["image"], image)
                self.assertIn(mount, [m["mountPath"] for m in container["volumeMounts"]])
                if name != "standalone-chromium":
                    self.assertEqual(deployment["spec"].get("strategy", {}).get("type"), "Recreate")
                    volume_name = next(m["name"] for m in container["volumeMounts"] if m["mountPath"] == mount)
                    self.assertTrue(next(v for v in pod["volumes"] if v["name"] == volume_name).get("persistentVolumeClaim"))
                else:
                    shm = next(v for v in pod["volumes"] if v["name"] == "dshm")["emptyDir"]
                    self.assertEqual(shm, {"medium": "Memory", "sizeLimit": "2Gi"})

if __name__ == "__main__":
    unittest.main()
