"""Traefik's management API must never be published without TLS and an allowlist."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/core-services/traefik"
HELM = os.environ.get("HELM", "helm")


def render():
    result = subprocess.run(
        [HELM, "template", "traefik", str(CHART), "--namespace", "core-services"],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def values():
    return yaml.safe_load((CHART / "values.yaml").read_text())


class TraefikManagementTest(unittest.TestCase):
    def test_dashboard_ingress_routes_are_tls_and_allowlisted(self):
        resources = render()
        api_routes = [d for d in resources
                      if d.get("kind") == "IngressRoute"
                      and any(s.get("name") == "api@internal"
                              for route in d["spec"]["routes"]
                              for s in route.get("services", []))]
        self.assertTrue(api_routes, "expected the HTTPS dashboard route to exist")
        for route in api_routes:
            with self.subTest(route=route["metadata"]["name"]):
                spec = route["spec"]
                # Every route exposing the internal API must terminate TLS and
                # pass through the dashboard allowlist; Traefik owns three
                # entrypoints and `traefik` is plain HTTP without middleware.
                self.assertIn("websecure", spec["entryPoints"])
                self.assertTrue(spec.get("tls", {}).get("secretName"))
                middlewares = [m["name"] for r in spec["routes"]
                               for m in r.get("middlewares", [])]
                self.assertIn("dashboard-local-only", middlewares)

    def test_dashboard_allowlist_is_explicit_local_ranges(self):
        middleware = next(d for d in render()
                          if d["kind"] == "Middleware"
                          and d["metadata"]["name"] == "dashboard-local-only")
        ranges = middleware["spec"]["ipAllowList"]["sourceRange"]
        self.assertEqual(ranges, values()["dashboardAllowList"])
        self.assertNotIn("10.0.0.0/8", ranges)
        self.assertNotIn("172.16.0.0/12", ranges)
        self.assertNotIn("192.168.0.0/16", ranges)
        # In-cluster callers (the Uptime Kuma monitor) reach the route with
        # their pod address, not a LAN peer.
        for cidr in ("10.42.0.0/16", "10.43.0.0/16"):
            self.assertIn(cidr, ranges)

    def test_management_entrypoint_is_not_published(self):
        service = next(d for d in render()
                       if d["kind"] == "Service"
                       and d["metadata"]["name"] == "traefik")
        names = {port["name"] for port in service["spec"]["ports"]}
        ports = {port["port"] for port in service["spec"]["ports"]}
        self.assertNotIn("traefik", names)
        self.assertNotIn(values()["traefik"]["ports"]["traefik"]["exposedPort"], ports)
        # The web entrypoints must keep their published ports and NodePorts.
        published = {p["name"]: p for p in service["spec"]["ports"]}
        self.assertEqual(published["web"]["nodePort"],
                         values()["traefik"]["ports"]["web"]["nodePort"])
        self.assertEqual(published["websecure"]["nodePort"],
                         values()["traefik"]["ports"]["websecure"]["nodePort"])


if __name__ == "__main__":
    unittest.main()
