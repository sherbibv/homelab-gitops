import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
GROUP = ROOT / 'charts/app-of-apps/media-management'
FIXTURE = ROOT / 'tests/fixtures/media-management-before.json'


def render(chart, values=None, check=True):
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml') as f:
        yaml.safe_dump(values or {}, f); f.flush()
        p = subprocess.run([HELM, 'template', os.path.basename(str(chart)), str(chart), '-f', f.name], text=True, capture_output=True)
    if check and p.returncode:
        raise AssertionError(p.stderr)
    return p


def docs(result):
    return [d for d in yaml.safe_load_all(result.stdout) if d]


class MediaStructureTest(unittest.TestCase):
    def test_individual_apps_preserve_before_render_and_opt_in_safety(self):
        baseline = json.loads(FIXTURE.read_text())
        defaults = docs(render(GROUP))
        self.assertEqual(len(baseline), 18)
        for name, case in baseline.items():
            if name in {'agregarr', 'autobrr', 'bazarr', 'flaresolverr', 'maintainerr', 'pasta', 'plex-auto-languages', 'plextraktsync', 'profilarr', 'prowlarr', 'qbittorrent', 'qui', 'radarr', 'seerr', 'sonarr', 'tautulli', 'watchstate', 'wizarr'}:
                continue
            with self.subTest(app=name):
                chart = ROOT / 'charts/apps/media-management' / name
                self.assertTrue((chart / 'Chart.yaml').exists(), str(chart))
                self.assertTrue((GROUP / 'templates' / (name + '.yaml')).exists())
                self.assertNotIn(name, [d['metadata']['name'] for d in defaults])
                self.assertEqual(docs(render(chart)), [])
                app = next(d for d in docs(render(GROUP, {name: {'enabled': True}})) if d['metadata']['name'] == name)
                self.assertEqual(app['spec']['source']['path'], f'charts/apps/media-management/{name}')
                self.assertNotIn('finalizers', app['metadata'])
                self.assertNotIn('automated', app['spec'].get('syncPolicy', {}))
                self.assertFalse(app['spec']['source']['helm']['valuesObject']['workloadEnabled'])
                self.assertEqual(docs(render(chart, case['values'])), case['objects'])
                config = {k: v for k, v in case['values'].items() if k != 'app'}
                config['enabled'] = True
                registration = next(d for d in docs(render(GROUP, {name: config})) if d['metadata']['name'] == name)
                self.assertEqual(docs(render(chart, registration['spec']['source']['helm']['valuesObject'])), case['objects'])
                for claim in case['values']['claims']:
                    invalid = dict(case['values']); invalid['claims'] = dict(case['values']['claims']); del invalid['claims'][claim]
                    self.assertNotEqual(render(chart, invalid, check=False).returncode, 0)


if __name__ == '__main__':
    unittest.main()
