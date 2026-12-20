import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
VALUES = ROOT / 'charts/apps/core-services/crowdsec/values.yaml'

# each source: (namespace, pod glob, program label, collection that parses it)
SOURCES = [
    ('core-services', 'traefik-*', 'traefik', 'crowdsecurity/traefik'),
    ('core-services', 'authentik-server-*', 'authentik', 'firix/authentik'),
    ('media-services', 'plex-*', 'plex', 'crowdsecurity/plex'),
]
SHARED = ('crowdsecurity/linux', 'crowdsecurity/http-cve',
          'crowdsecurity/whitelist-good-actors', 'crowdsecurity/sshd')


class CrowdSecAcquisitionTest(unittest.TestCase):
    """A collection without matching acquisition detects nothing, and vice versa."""

    def setUp(self):
        self.agent = yaml.safe_load(VALUES.read_text())['crowdsec']['agent']
        env = {e['name']: e['value'] for e in self.agent['env']}
        self.collections = env['COLLECTIONS'].split()

    def test_every_source_is_tailed_and_labelled(self):
        got = [(a['namespace'], a['podName'], a['program']) for a in self.agent['acquisition']]
        self.assertEqual(got, [(ns, pod, prog) for ns, pod, prog, _ in SOURCES])

    def test_each_source_has_its_own_collection(self):
        for *_, collection in SOURCES:
            self.assertIn(collection, self.collections)

    def test_the_generic_collections_are_still_installed(self):
        for collection in SHARED:
            self.assertIn(collection, self.collections)

    def test_community_collections_are_the_reviewed_ones_only(self):
        # Each non-official item is a supply-chain decision taken explicitly. firix/authentik
        # is reviewed (30 lines, server-side client_ip, single-IP bans) and is the only way
        # to see username enumeration. Proxmox/PBS items read the hypervisor's syslog.
        allowed = {'firix/authentik'}
        community = {c for c in self.collections if not c.startswith('crowdsecurity/')}
        self.assertEqual(community, allowed)

    def test_the_other_media_apps_whitelist_their_own_noise(self):
        # Official whitelist parsers, same class as the Plex one (which the plex
        # collection installs). Jellyfin: 404 thumbs on Roku/Swiftfin. Seerr: 404s
        # while browsing detail pages.
        env = {e['name']: e['value'] for e in self.agent['env']}
        parsers = env.get('PARSERS', '').split()
        self.assertIn('crowdsecurity/jellyfin-whitelist', parsers)
        self.assertIn('crowdsecurity/jellyseerr-whitelist', parsers)

    def test_plex_noise_comes_from_the_official_collection_only(self):
        # crowdsecurity/plex IS the plex-allowlist parser. Installing the same file a
        # second time through PARSERS is noise, not extra protection.
        env = {e['name']: e['value'] for e in self.agent['env']}
        self.assertIn('crowdsecurity/plex', self.collections)
        self.assertNotIn('plex-allowlist', env.get('PARSERS', ''))
        # and every parser named there is official
        self.assertTrue(all(x.startswith('crowdsecurity/') for x in env.get('PARSERS', '').split()))

    def test_container_log_polling_stays_on(self):
        # Container log paths are symlinks; without polling, rotation is missed.
        for acquisition in self.agent['acquisition']:
            self.assertTrue(acquisition.get('poll_without_inotify'), acquisition['podName'])


    def test_tvheadend_has_both_bruteforce_tiers(self):
        # TVHeadend answers a wrong password with 403, so the hub's 401-based rules miss
        # it. Two tiers: a burst rule for hammering, a slow one for a patient guesser
        # (measured: six sequential attempts alone produce no decision). Both are
        # router-scoped so every endpoint counts, and both ignore the bouncer's own 403s,
        # or a banned address would keep extending its own ban by retrying.
        import os, subprocess
        helm = os.environ.get('HELM', 'helm')
        chart = ROOT / 'charts/apps/core-services/crowdsec'
        p = subprocess.run([helm, 'template', 'crowdsec', str(chart),
                            '--namespace', 'core-services'], text=True, capture_output=True)
        docs = [d for d in yaml.safe_load_all(p.stdout) if d]
        cm = next(d for d in docs if d.get('kind') == 'ConfigMap'
                  and d['metadata']['name'] == 'crowdsec-scenario-tvheadend-bf')
        tiers = {name: yaml.safe_load(body) for name, body in cm['data'].items()}

        expected = {'tvheadend-bf-fast.yaml': (5, '10s'),
                    'tvheadend-bf-slow.yaml': (10, '1m')}
        self.assertEqual(set(tiers), set(expected))
        for filename, (capacity, leakspeed) in expected.items():
            scenario = tiers[filename]
            self.assertEqual(scenario['capacity'], capacity, filename)
            self.assertEqual(scenario['leakspeed'], leakspeed, filename)
            self.assertEqual(scenario['type'], 'leaky')
            self.assertIn("contains 'tvheadend-public'", scenario['filter'], filename)
            self.assertIn("traefik_server_url != '-'", scenario['filter'], filename)
            self.assertNotIn('/gui', scenario['filter'], filename)
            self.assertTrue(scenario['name'].startswith('local/'), filename)

        agent = next(d for d in docs if d.get('kind') == 'DaemonSet'
                     and d['metadata']['name'] == 'crowdsec-agent')
        mounts = [m['mountPath'] for m in
                  agent['spec']['template']['spec']['containers'][0]['volumeMounts']]
        for filename in expected:
            self.assertIn('/etc/crowdsec/scenarios/local/' + filename, mounts)


if __name__ == '__main__':
    unittest.main()
