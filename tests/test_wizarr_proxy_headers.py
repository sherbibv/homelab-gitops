import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
CHART = ROOT / 'charts/apps/media-management/wizarr'

HOPS = ('PROXY_FIX_X_FOR', 'PROXY_FIX_X_PROTO', 'PROXY_FIX_X_HOST',
        'PROXY_FIX_X_PORT', 'PROXY_FIX_X_PREFIX')


def configmap_data():
    p = subprocess.run([HELM, 'template', 'wizarr', str(CHART),
                        '--namespace', 'media-management'],
                       text=True, capture_output=True)
    if p.returncode:
        raise AssertionError(p.stderr)
    for doc in yaml.safe_load_all(p.stdout):
        if doc and doc.get('kind') == 'ConfigMap':
            return doc['data']
    raise AssertionError('no ConfigMap rendered')


class WizarrProxyHeadersTest(unittest.TestCase):
    """Wizarr's docs require the hop counts alongside TRUST_PROXY_HEADERS."""

    def test_trust_is_switched_on(self):
        self.assertEqual(configmap_data()['TRUST_PROXY_HEADERS'], 'true')

    def test_every_hop_count_is_set_for_one_proxy(self):
        # One proxy (Traefik) fronts this app. A count of 0 leaves the headers
        # untrusted: Wizarr sees Traefik's plain-HTTP hop, so X-Forwarded-Proto
        # is not honored and cookies omit the Secure flag.
        data = configmap_data()
        for key in HOPS:
            self.assertEqual(data.get(key), '1', key)

    def test_no_hop_count_is_left_unset(self):
        self.assertEqual(sorted(k for k in configmap_data() if k.startswith('PROXY_FIX_')),
                         sorted(HOPS))


if __name__ == '__main__':
    unittest.main()
