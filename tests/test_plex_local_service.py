import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
PLEX = ROOT / 'charts/apps/media-services/plex'


def render(values=None):
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml') as f:
        yaml.safe_dump(values or {}, f)
        f.flush()
        p = subprocess.run([HELM, 'template', 'plex', str(PLEX), '-f', f.name],
                           text=True, capture_output=True)
    if p.returncode:
        raise AssertionError(p.stderr)
    return [d for d in yaml.safe_load_all(p.stdout) if d]


class PlexLocalServiceTest(unittest.TestCase):
    """Plex is served two ways on purpose; confusing them changes who is exposed."""

    def services(self, values=None):
        return {d['metadata']['name']: d for d in render(values) if d.get('kind') == 'Service'}

    def test_lan_clients_get_a_direct_service(self):
        # The ingress path stays on the ClusterIP service; the LAN path is a
        # separate LoadBalancer so home playback never hairpins through Cloudflare.
        svcs = self.services()
        self.assertEqual(svcs['plex']['spec']['type'], 'ClusterIP')
        local = svcs['plex-local']
        self.assertEqual(local['spec']['type'], 'LoadBalancer')
        self.assertEqual([p['port'] for p in local['spec']['ports']], [32400])

    def test_lan_service_preserves_the_client_address(self):
        # SNAT turns every LAN viewer into the same pod-network address, which
        # makes Plex call them remote and apply its remote-streaming limits.
        svcs = self.services()
        self.assertEqual(svcs['plex-local']['spec']['externalTrafficPolicy'], 'Local')
        self.assertNotIn('externalTrafficPolicy', svcs['plex']['spec'])

    def test_neither_service_pins_a_node_port(self):
        for name, svc in self.services().items():
            for port in svc['spec']['ports']:
                self.assertNotIn('nodePort', port, f"{name} pins a nodePort")

    def test_both_services_select_the_same_pods_on_the_same_port(self):
        svcs = self.services()
        self.assertEqual(svcs['plex']['spec']['selector'], svcs['plex-local']['spec']['selector'])
        self.assertEqual([p['port'] for p in svcs['plex']['spec']['ports']],
                         [p['port'] for p in svcs['plex-local']['spec']['ports']])

    def test_ingress_requests_keep_targeting_the_clusterip_service(self):
        # A route pointing at the LoadBalancer would put LAN-only exposure on the
        # public path, which is the opposite of the intent.
        for doc in render():
            if doc.get('kind') == 'IngressRequest':
                self.assertEqual(doc['spec']['serviceName'], 'plex', doc['metadata']['name'])

    def test_the_lan_service_can_be_turned_off(self):
        svcs = self.services({'service': {'local': {'enabled': False}}})
        self.assertNotIn('plex-local', svcs)
        self.assertIn('plex', svcs)


if __name__ == '__main__':
    unittest.main()
