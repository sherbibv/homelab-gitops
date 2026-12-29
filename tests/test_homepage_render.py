"""Validate the configuration Homepage actually receives from Helm."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/utility-services/homepage"


class HomepageRenderTest(unittest.TestCase):
    def test_services_are_valid_and_have_nested_links(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "homepage", str(CHART),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        documents = list(yaml.safe_load_all(output))
        config = next(doc for doc in documents if doc and doc.get("kind") == "ConfigMap"
                      and doc["metadata"]["name"] == "homepage-services")
        groups = yaml.safe_load(config["data"]["services.yaml"])
        self.assertIsInstance(groups, list)
        rendered = config["data"]["services.yaml"]
        self.assertNotRegex(rendered, r"my\.nextdns\.io/\d+")
        self.assertIn("HOMEPAGE_VAR_NEXTDNS_ID", rendered)
        for group in groups:
            self.assertEqual(len(group), 1)
            for entry in next(iter(group.values())):
                self.assertEqual(len(entry), 1, entry)
                details = next(iter(entry.values()))
                self.assertIsInstance(details, dict)
                self.assertTrue(details.get("href"))
                self.assertTrue(details.get("description"))

    def test_uptime_kuma_widget_targets_the_published_status_page(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "homepage", str(CHART),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        documents = list(yaml.safe_load_all(output))
        config = next(doc for doc in documents if doc and doc.get("kind") == "ConfigMap"
                      and doc["metadata"]["name"] == "homepage-services")
        groups = yaml.safe_load(config["data"]["services.yaml"])
        tile = next(details for group in groups
                    for entry in next(iter(group.values()))
                    if "Uptime Kuma" in entry
                    for details in [entry["Uptime Kuma"]])
        self.assertEqual(tile["widget"], {
            "type": "uptimekuma",
            "url": "http://uptime-kuma.utility-services.svc.cluster.local:3001",
            "slug": "homelab",
        })

    def test_speedtest_widget_uses_the_authenticated_v1_api(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "homepage", str(CHART),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        documents = list(yaml.safe_load_all(output))
        config = next(doc for doc in documents if doc and doc.get("kind") == "ConfigMap"
                      and doc["metadata"]["name"] == "homepage-services")
        groups = yaml.safe_load(config["data"]["services.yaml"])
        tile = next(details for group in groups
                    for entry in next(iter(group.values()))
                    if "Speedtest" in entry
                    for details in [entry["Speedtest"]])
        self.assertEqual(tile["widget"], {
            "type": "speedtest",
            "url": "http://speedtest-tracker.utility-services.svc.cluster.local",
            "version": 2,
            "key": "{{HOMEPAGE_VAR_SPEEDTEST_KEY}}",
        })

    def test_argocd_widget_uses_the_readonly_api_token(self):
        output = subprocess.run(
            [os.environ.get("HELM", "helm"), "template", "homepage", str(CHART),
             "--namespace", "utility-services"],
            capture_output=True, text=True, check=True,
        ).stdout
        documents = list(yaml.safe_load_all(output))
        config = next(doc for doc in documents if doc and doc.get("kind") == "ConfigMap"
                      and doc["metadata"]["name"] == "homepage-services")
        groups = yaml.safe_load(config["data"]["services.yaml"])
        tile = next(details for group in groups
                    for entry in next(iter(group.values()))
                    if "Argo CD" in entry
                    for details in [entry["Argo CD"]])
        self.assertEqual(tile["widget"], {
            "type": "argocd",
            "url": "http://argocd-server.core-services.svc.cluster.local",
            "key": "{{HOMEPAGE_VAR_ARGOCD_KEY}}",
        })


if __name__ == "__main__":
    unittest.main()
