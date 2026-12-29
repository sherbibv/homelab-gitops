"""Validate the configuration Homepage actually receives from Helm."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/utility-services/homepage"


def render_homepage_config():
    output = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", "homepage", str(CHART),
         "--namespace", "utility-services"],
        capture_output=True, text=True, check=True,
    ).stdout
    documents = list(yaml.safe_load_all(output))
    return next(doc for doc in documents if doc and doc.get("kind") == "ConfigMap"
                and doc["metadata"]["name"] == "homepage-services")


def group_names(groups):
    return [next(iter(group)) for group in groups]


def entries_of(group):
    return next(iter(group.values()))


def iter_services(groups):
    """Yield (name, details) for every service, descending into nested groups."""
    for group in groups:
        for entry in entries_of(group):
            name = next(iter(entry))
            details = entry[name]
            if isinstance(details, list):
                yield from iter_services([{name: details}])
            else:
                yield name, details


class HomepageRenderTest(unittest.TestCase):
    def test_services_are_valid_and_have_nested_links(self):
        config = render_homepage_config()
        groups = yaml.safe_load(config["data"]["services.yaml"])
        self.assertIsInstance(groups, list)
        rendered = config["data"]["services.yaml"]
        self.assertNotRegex(rendered, r"my\.nextdns\.io/\d+")
        self.assertIn("HOMEPAGE_VAR_NEXTDNS_ID", rendered)
        services = list(iter_services(groups))
        self.assertTrue(services)
        for name, details in services:
            self.assertIsInstance(details, dict, name)
            self.assertTrue(details.get("href"), name)
            self.assertTrue(details.get("description"), name)

    def test_main_layout_topology_and_order(self):
        groups = yaml.safe_load(render_homepage_config()["data"]["services.yaml"])
        self.assertEqual(group_names(groups), ["Main", "Home automation"])

        main = entries_of(groups[0])
        self.assertEqual(group_names(main), ["Media management", "Right Column", "Network"])

        media_mgmt = entries_of(main[0])
        self.assertEqual(group_names(media_mgmt),
                         ["Media management col 1", "Media management col 2"])

        def service_names(group_list):
            return [next(iter(entry)) for entry in group_list]

        self.assertEqual(service_names(entries_of(media_mgmt[0])),
                         ["Sonarr", "Seerr", "Bazarr", "Profilarr"])
        self.assertEqual(service_names(entries_of(media_mgmt[1])),
                         ["Radarr", "Autobrr", "qui", "CrossWatch"])

        right = entries_of(main[1])
        self.assertEqual(group_names(right), ["Media", "Tools"])
        self.assertEqual(service_names(entries_of(right[0])),
                         ["Plex", "Jellyfin", "TVHeadend", "Music Assistant", "Vibepollo"])
        self.assertEqual(service_names(entries_of(right[1])),
                         ["Paperless-ngx", "Scrutiny", "ChangeDetection", "Hermes agent"])

        self.assertEqual(service_names(entries_of(main[2])),
                         ["Uptime Kuma", "Speedtest", "Argo CD", "Vault", "Authentik",
                          "Traefik", "CrowdSec", "NextDNS", "Unifi"])

        self.assertEqual(service_names(entries_of(groups[1])),
                         ["Home Assistant", "Frigate", "PVE-UPS"])

    def test_layout_settings_and_custom_css(self):
        config = render_homepage_config()
        settings = yaml.safe_load(config["data"]["settings.yaml"])
        main = settings["layout"]["Main"]
        self.assertEqual(main["style"], "row")
        self.assertEqual(main["columns"], 4)
        self.assertIs(main["header"], False)
        media_mgmt = main["Media management"]
        self.assertEqual(media_mgmt["style"], "row")
        self.assertEqual(media_mgmt["columns"], 2)
        self.assertEqual(media_mgmt["Media management col 1"],
                         {"header": False, "style": "column"})
        self.assertEqual(media_mgmt["Media management col 2"],
                         {"header": False, "style": "column"})
        right = main["Right Column"]
        self.assertEqual(right["style"], "column")
        self.assertEqual(right["Tools"], {"style": "column"})
        self.assertEqual(right["Media"], {"style": "column"})
        self.assertEqual(main["Network"], {"style": "column"})
        self.assertEqual(settings["layout"]["Home automation"],
                         {"style": "row", "columns": 4})

        css = config["data"]["custom.css"]
        self.assertIn('div[class*="lg:grid-cols-4"] > div:nth-child(1)', css)
        self.assertIn("grid-column: span 2 / span 2 !important;", css)

    def test_uptime_kuma_widget_targets_the_published_status_page(self):
        groups = yaml.safe_load(render_homepage_config()["data"]["services.yaml"])
        tile = dict(iter_services(groups))["Uptime Kuma"]
        self.assertEqual(tile["widget"], {
            "type": "uptimekuma",
            "url": "http://uptime-kuma.utility-services.svc.cluster.local:3001",
            "slug": "homelab",
        })

    def test_speedtest_widget_uses_the_authenticated_v1_api(self):
        groups = yaml.safe_load(render_homepage_config()["data"]["services.yaml"])
        tile = dict(iter_services(groups))["Speedtest"]
        self.assertEqual(tile["widget"], {
            "type": "speedtest",
            "url": "http://speedtest-tracker.utility-services.svc.cluster.local",
            "version": 2,
            "key": "{{HOMEPAGE_VAR_SPEEDTEST_KEY}}",
        })

    def test_argocd_widget_uses_the_readonly_api_token(self):
        groups = yaml.safe_load(render_homepage_config()["data"]["services.yaml"])
        tile = dict(iter_services(groups))["Argo CD"]
        self.assertEqual(tile["widget"], {
            "type": "argocd",
            "url": "http://argocd-server.core-services.svc.cluster.local",
            "key": "{{HOMEPAGE_VAR_ARGOCD_KEY}}",
        })


if __name__ == "__main__":
    unittest.main()
