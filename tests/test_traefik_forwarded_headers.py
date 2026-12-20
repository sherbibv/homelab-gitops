import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / 'charts/apps/core-services/traefik'


class TraefikForwardedHeadersTest(unittest.TestCase):
    """What backends see behind Cloudflare depends on these two settings together."""

    def setUp(self):
        self.values = yaml.safe_load((CHART / 'values.yaml').read_text())
        self.ports = self.values['traefik']['ports']

    def test_no_entrypoint_appends_its_own_hop(self):
        # Cloudflare appends the visitor as the last X-Forwarded-For entry. Apps
        # that read from the right end (Plex does) see the visitor only when
        # Traefik stops appending its own address after it.
        for entrypoint in ('web', 'websecure'):
            fh = self.ports[entrypoint]['forwardedHeaders']
            self.assertIs(fh.get('notAppendXForwardedFor'), True, entrypoint)

    def test_cloudflare_ranges_stay_trusted(self):
        # The whole point rests on Traefik trusting Cloudflare's header in the
        # first place; losing trustedIPs would silently return edge addresses.
        web = self.ports['web']['forwardedHeaders']['trustedIPs']
        secure = self.ports['websecure']['forwardedHeaders']['trustedIPs']
        self.assertEqual(web, secure)
        self.assertIn('173.245.48.0/20', web)
        self.assertIn('162.158.0.0/15', web)
        self.assertIn('2606:4700::/32', web)

    def test_allowlist_still_matches_the_connection_peer(self):
        # ipAllowList compares the TCP peer. An ipStrategy here would make it
        # read the forwarded header and accept client-supplied addresses.
        template = (CHART / 'templates/middleware-allowlist.yaml').read_text()
        self.assertNotIn('ipStrategy', template)

    def test_allowlist_uses_the_same_cloudflare_ranges(self):
        template = (CHART / 'templates/middleware-allowlist.yaml').read_text()
        self.assertIn('.Values.traefik.ports.web.forwardedHeaders.trustedIPs', template)
        self.assertTrue(self.values['allowList']['localRanges'])


if __name__ == '__main__':
    unittest.main()
