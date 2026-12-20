# Probe checks: configured readiness, startup, and liveness probes render correctly.
# Every container under test must expose a readiness probe on a named port, with a
# startup gate in front of liveness and the expected thresholds.

import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')

# chart path -> container -> (port name, path, liveness expected)
PILOT = {
    # batch 1
    ('media-management/qbittorrent', 'qbittorrent'): {'port': 'http', 'path': '/'},
    ('media-services/jellyfin', 'jellyfin'): {'port': 'http', 'path': '/health'},
    ('core-services/crowdsec', 'crowdsec-lapi'): {'port': 'lapi', 'path': '/health'},
    ('home-automation/frigate', 'frigate'): {'port': 'http', 'path': '/api/version'},
    ('utility-services/paperless-ngx', 'paperless-ngx'): {'port': 'http', 'path': '/', 'httpget': True},
    ('utility-services/paperless-ngx', 'postgres-paperless-ngx'): {'exec': 'pg_isready'},
    ('utility-services/paperless-ngx', 'redis-paperless-ngx'): {'exec': 'redis-cli'},
    # batch 2: the media-management family
    ('media-management/prowlarr', 'prowlarr'): {'port': 'http', 'path': '/ping'},
    ('media-management/radarr', 'radarr'): {'port': 'http', 'path': '/ping'},
    ('media-management/sonarr', 'sonarr'): {'port': 'http', 'path': '/ping'},
    ('media-management/bazarr', 'bazarr'): {'port': 'http', 'path': '/'},
    ('media-management/wizarr', 'wizarr'): {'port': 'http', 'path': '/health'},
    ('media-management/watchstate', 'watchstate'): {'port': 'http', 'path': '/'},
    ('media-management/agregarr', 'agregarr'): {'port': 'http', 'path': '/api/v1/status'},
    ('media-management/tautulli', 'tautulli'): {'port': 'http', 'path': '/'},
    ('media-management/pasta', 'pasta'): {'port': 'http', 'path': '/'},
    ('media-management/qui', 'qui'): {'port': 'http', 'path': '/health'},
    ('media-management/profilarr', 'profilarr'): {'port': 'http', 'path': '/'},
    # batch 3
    ('media-services/plex', 'plex'): {'port': 'http', 'path': '/identity'},
    ('media-management/autobrr', 'autobrr'): {'port': 'http', 'path': '/'},
    ('core-services/crowdsec-ui', 'crowdsec-web-ui'): {'port': 'http', 'path': '/'},
    ('utility-services/flaresolverr', 'flaresolverr'): {'port': 'http', 'path': '/health'},
    ('utility-services/netronome', 'netronome'): {'port': 'http', 'path': '/health'},
    ('utility-services/pairdrop', 'pairdrop'): {'port': 'http', 'path': '/'},
    # batch 4
    ('core-services/authentik', 'postgres'): {'exec': 'pg_isready'},
    ('utility-services/iperf3', 'iperf3'): {'tcp': 'iperf3-tcp'},
}


# Containers whose probes are rendered by an upstream subchart use the upstream
# cadence. The exemption keeps the rule strict for locally managed probes, and
# each entry states why it is exempt.
UPSTREAM_PROBES = {
    ('core-services/crowdsec', 'crowdsec-lapi'):
        "the upstream crowdsec chart hardcodes liveness periodSeconds: 10; the startup "
        "gate and the readiness thresholds are still asserted below.",
}


def render(chart):
    name = Path(chart).name
    result = subprocess.run([HELM, 'template', name, str(chart)], text=True, capture_output=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return [d for d in yaml.safe_load_all(result.stdout) if d]


def containers(chart):
    """Yield (workload name, container) for every workload in one chart."""
    for doc in render(chart):
        if doc.get('kind') not in ('Deployment', 'StatefulSet'):
            continue
        for container in doc['spec']['template']['spec']['containers']:
            yield doc['metadata']['name'], container


class PilotProbeTest(unittest.TestCase):
    def test_pilot_probes_render_with_named_ports_and_a_startup_gate(self):
        for (chart, name), spec in PILOT.items():
            with self.subTest(chart=chart, container=name):
                found = dict((c['name'], c) for _, c in containers(ROOT / 'charts/apps' / chart))
                self.assertIn(name, found)
                container = found[name]

                readiness = container['readinessProbe']
                startup = container['startupProbe']
                self.assertEqual(readiness['timeoutSeconds'], 5)
                self.assertEqual(readiness['failureThreshold'], 3)
                self.assertEqual(startup['timeoutSeconds'], 5)
                self.assertGreaterEqual(startup['periodSeconds'] * startup['failureThreshold'], 120)

                declared = {p['name'] for p in container.get('ports', [])}
                if 'exec' in spec:
                    self.assertIn(spec['exec'], ' '.join(readiness['exec']['command']))
                    self.assertIn(spec['exec'], ' '.join(startup['exec']['command']))
                elif 'tcp' in spec:
                    self.assertEqual(readiness['tcpSocket']['port'], spec['tcp'])
                    self.assertEqual(startup['tcpSocket']['port'], spec['tcp'])
                    self.assertIn(readiness['tcpSocket']['port'], declared)
                else:
                    for probe in (readiness, startup):
                        self.assertEqual(probe['httpGet']['path'], spec['path'])
                        self.assertEqual(probe['httpGet']['port'], spec['port'])
                        self.assertIn(probe['httpGet']['port'], declared)

                if spec.get('httpget'):
                    self.assertIn('httpHeaders', readiness['httpGet'])

    def test_pilot_liveness_is_http_and_sits_behind_startup(self):
        """Liveness is added only where the process serves a health path from memory.

        The datastores and paperless-ngx deliberately have none: a restart under an exclusive
        lock is worse than an unready pod, and readiness already takes them out of the Service.
        """
        without_liveness = {
            ('utility-services/paperless-ngx', 'paperless-ngx'),
            ('utility-services/paperless-ngx', 'postgres-paperless-ngx'),
            ('utility-services/paperless-ngx', 'redis-paperless-ngx'),
            ('core-services/authentik', 'postgres'),
            ('utility-services/iperf3', 'iperf3'),
        }
        for (chart, name), spec in PILOT.items():
            with self.subTest(chart=chart, container=name):
                container = dict((c['name'], c) for _, c in containers(ROOT / 'charts/apps' / chart))[name]
                if (chart, name) in without_liveness:
                    self.assertNotIn('livenessProbe', container)
                    continue
                liveness = container['livenessProbe']
                self.assertNotIn('exec', liveness, 'liveness must not depend on a tool in the image')
                self.assertEqual(liveness['httpGet']['path'], spec['path'])
                self.assertEqual(liveness['httpGet']['port'], spec['port'])
                if (chart, name) in UPSTREAM_PROBES:
                    self.assertTrue(UPSTREAM_PROBES[(chart, name)])
                else:
                    self.assertGreaterEqual(liveness['periodSeconds'], 20)
                self.assertEqual(liveness['failureThreshold'], 3)


if __name__ == '__main__':
    unittest.main()
