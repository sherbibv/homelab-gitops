"""Group charts register every application the upstream way, in the right namespace."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get("HELM", "helm")
GROUPS_DIR = ROOT / "charts/app-of-apps"

GROUPS = {
    "media-management": (
        "media-management",
        ["autobrr", "bazarr", "crosswatch", "maintainerr", "pasta", "plex-auto-languages",
         "plextraktsync", "profilarr", "prowlarr", "qbittorrent", "qui", "radarr", "seerr",
         "sonarr", "tautulli", "watchstate", "wizarr"],
    ),
    "media-services": ("media-services", ["jellyfin", "music-assistant", "plex"]),
    "home-automation": ("home-automation", ["frigate"]),
}


def render_group(group: str, namespace: str):
    r = subprocess.run([HELM, "template", "t", str(GROUPS_DIR / group), "--namespace", namespace],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [d for d in yaml.safe_load_all(r.stdout) if d]


class MediaGroupTest(unittest.TestCase):
    def test_every_app_is_registered_in_its_group(self):
        for group, (namespace, apps) in GROUPS.items():
            with self.subTest(group=group):
                names = sorted(d["metadata"]["name"] for d in render_group(group, namespace)
                               if d["kind"] == "Application")
                self.assertEqual(names, sorted(apps))

    def test_applications_point_at_their_chart_and_namespace(self):
        for group, (namespace, _apps) in GROUPS.items():
            for app in render_group(group, namespace):
                name = app["metadata"]["name"]
                if app["kind"] != "Application":
                    continue
                with self.subTest(group=group, app=name):
                    src = app["spec"]["source"]
                    self.assertEqual(src["path"], f"charts/apps/{group}/{name}")
                    # one shape everywhere: the chart's own values.yaml is the only
                    # configuration, so the Application carries no helm block at all
                    self.assertNotIn("helm", src)
                    self.assertEqual(app["spec"]["destination"]["namespace"], namespace)

    def test_no_group_passes_configuration_to_a_chart(self):
        """Every setting belongs in the chart's values.yaml, none in the group."""
        for group, (namespace, _apps) in GROUPS.items():
            for app in render_group(group, namespace):
                if app["kind"] != "Application":
                    continue
                with self.subTest(group=group, app=app["metadata"]["name"]):
                    self.assertNotIn("helm", app["spec"]["source"])
