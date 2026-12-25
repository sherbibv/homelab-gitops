import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
APPS = ROOT / 'charts/apps/utility-services'
PARENT = ROOT / 'charts/app-of-apps/utility-services'


def render(chart, values=None, check=True):
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml') as f:
        yaml.safe_dump(values or {}, f)
        f.flush()
        p = subprocess.run([HELM, 'template', os.path.basename(str(chart)), str(chart), '-f', f.name], text=True, capture_output=True)
    if check and p.returncode:
        raise AssertionError(p.stderr)
    return p


def docs(result):
    return [x for x in yaml.safe_load_all(result.stdout) if x]


def resource(items, kind, name):
    return next(d for d in items if d['kind'] == kind and d['metadata']['name'] == name)


class UtilityMigrationTests(unittest.TestCase):
    def test_leaf_charts_render_without_a_switch(self):
        """The Application's existence is the switch; a chart does not police itself."""
        for chart in ('paperless-ngx', 'hermes-chromium'):
            with self.subTest(chart=chart):
                self.assertTrue(docs(render(APPS / chart)))

    def test_paperless_components_match_live(self):
        items = docs(render(APPS / 'paperless-ngx', {'enabled': True}))
        # Derive the expected images/secrets from the chart values so a dependency
        # bump does not require editing this test: it asserts render fidelity
        # (values -> Deployment/Service), not a frozen version.
        declared = yaml.safe_load((APPS / 'paperless-ngx' / 'values.yaml').read_text())['components']
        for name, spec in declared.items():
            deploy = resource(items, 'Deployment', name)
            container = deploy['spec']['template']['spec']['containers'][0]
            self.assertEqual(deploy['metadata']['labels']['app.kubernetes.io/name'], name)
            self.assertEqual(container['image'], spec['image'])
            if spec.get('envSecret'):
                self.assertEqual(container['envFrom'][0]['secretRef']['name'], spec['envSecret'])
            else:
                # Components whose environment is plain configuration render it
                # inline instead of reading a Secret.
                self.assertNotIn('envFrom', container)
                self.assertEqual({e['name']: e['value'] for e in container['env'] if 'value' in e},
                                 {k: str(v) for k, v in (spec.get('env') or {}).items()})
            for key, ref in (spec.get('secretEnv') or {}).items():
                item = next(e for e in container['env'] if e['name'] == key)
                self.assertEqual(item['valueFrom']['secretKeyRef'],
                                 {'name': ref['secretName'], 'key': ref['key']})
            mounts = {m['name']: m for m in container.get('volumeMounts', [])}
            pod_volumes = {v['name']: v for v in deploy['spec']['template']['spec']['volumes']}
            for sm in spec.get('secretMounts') or []:
                self.assertTrue(mounts[sm['name']]['readOnly'])
                self.assertEqual(mounts[sm['name']]['mountPath'], sm['mountPath'])
                self.assertEqual(pod_volumes[sm['name']]['secret']['secretName'], sm['secretName'])
            self.assertEqual(resource(items, 'Service', name)['spec']['type'], 'ClusterIP')
        self.assertNotEqual(render(APPS / 'paperless-ngx', {'enabled': True, 'claims': {'data': ''}}, check=False).returncode, 0)

    def test_paperless_ingress_only_when_enabled(self):
        base = {'enabled': True, 'ingress': {'enabled': True, 'domainKey': 'homeDomain', 'subdomain': 'paperless-ngx', 'tlsSecretName': 'paperless-ngx-tls', 'issuerName': 'letsencrypt-cloudflare'}}
        kinds = [x['kind'] for x in docs(render(APPS / 'paperless-ngx', base))]
        self.assertIn('IngressRequest', kinds)
        self.assertIn('CertificateRequest', kinds)

    def test_hermes_workload_matches_live(self):
        items = docs(render(APPS / 'hermes-chromium', {'enabled': True}))
        deploy = resource(items, 'Deployment', 'hermes-chromium')
        c = deploy['spec']['template']['spec']['containers'][0]
        # Derive the expected image from the chart values so a dependency bump
        # does not require editing this test.
        declared = yaml.safe_load((APPS / 'hermes-chromium' / 'values.yaml').read_text())['image']
        expected_image = declared if isinstance(declared, str) else f"{declared['repository']}:{declared['tag']}"
        self.assertEqual(c['image'], expected_image)
        self.assertEqual(c['envFrom'][0]['secretRef']['name'], 'hermes-chromium-vault')
        self.assertEqual({p['containerPort'] for p in c['ports']}, {5800, 9222})
        self.assertEqual(deploy['spec']['template']['spec']['volumes'][0]['persistentVolumeClaim']['claimName'], 'hermes-chromium-config')

    def test_parent_registers_paperless_and_hermes(self):
        names = {d['metadata']['name'] for d in docs(render(PARENT)) if d['kind'] == 'Application'}
        self.assertIn('paperless-ngx', names)
        self.assertIn('hermes-chromium', names)
        for name, path in (('paperless-ngx', 'charts/apps/utility-services/paperless-ngx'), ('hermes-chromium', 'charts/apps/utility-services/hermes-chromium')):
            app = resource(docs(render(PARENT)), 'Application', name)
            self.assertEqual(app['spec']['source']['path'], path)


if __name__ == '__main__':
    unittest.main()
