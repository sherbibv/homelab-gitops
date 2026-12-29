import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
CHART = ROOT / 'charts/apps/core-services/argocd'
PARENT = ROOT / 'charts/app-of-apps/core-services'


def render(chart, values=None):
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml') as f:
        yaml.safe_dump(values or {}, f)
        f.flush()
        return subprocess.run([HELM, 'template', 'argocd', str(chart), '-f', f.name], capture_output=True, text=True)


def docs(p):
    if p.returncode:
        raise AssertionError(p.stderr)
    return [d for d in yaml.safe_load_all(p.stdout) if d]


class ArgocdRouteTest(unittest.TestCase):
    def test_alm_style_route_and_certificate(self):
        items = docs(render(CHART))
        # The chart includes the upstream argo-cd dependency; assert on wrapper
        # objects and verify the dependency is rendered.
        own = sorted(x['kind'] for x in items
                     if x['kind'] in ('CertificateRequest', 'IngressRequest'))
        self.assertEqual(own, ['CertificateRequest', 'IngressRequest'])
        names = {(x['kind'], x['metadata']['name']) for x in items}
        self.assertIn(('Deployment', 'argocd-server'), names)
        self.assertIn(('Deployment', 'argocd-repo-server'), names)
        self.assertIn(('StatefulSet', 'argocd-application-controller'), names)
        # log levels belong in the params map: argocd-cm silently ignores them
        params = next(x for x in items if x['kind'] == 'ConfigMap'
                      and x['metadata']['name'] == 'argocd-cmd-params-cm')
        self.assertEqual(params['data']['controller.log.level'], 'warn')
        self.assertEqual(params['data']['server.insecure'], 'true')
        ingress = next(x for x in items if x['kind'] == 'IngressRequest')
        self.assertEqual(ingress['spec']['serviceName'], 'argocd-server')
        self.assertEqual(ingress['spec']['servicePort'], 'http')
        self.assertEqual(ingress['spec']['subdomain'], 'argocd')
        self.assertEqual(ingress['spec']['domainKey'], 'homeDomain')
        # absent means ALM's default (kv/data/domains); the invariant is the path, not the repetition
        self.assertEqual(ingress['spec'].get('vaultPath', 'kv/data/domains'), 'kv/data/domains')
        self.assertEqual(ingress['spec']['tls']['secretName'], 'argocd-certificate-secret')
        cert = next(x for x in items if x['kind'] == 'CertificateRequest')
        # ALM falls back to the internal ca-issuer when this is absent, and browsers warn
        self.assertEqual(cert['spec']['issuerName'], 'letsencrypt-cloudflare')

    def test_authentik_oidc_and_admin_group(self):
        items = docs(render(CHART))
        cm = next(x for x in items if x['kind'] == 'ConfigMap'
                  and x['metadata']['name'] == 'argocd-cm')
        self.assertEqual(cm['data']['admin.enabled'], 'false')
        self.assertEqual(cm['data']['accounts.homepage'], 'apiKey')
        oidc = yaml.safe_load(cm['data']['oidc.config'])
        self.assertEqual(oidc['name'], 'Authentik')
        self.assertEqual(oidc['issuer'], '$argocd-vault:dex.authentik.issuer')
        self.assertEqual(oidc['clientID'], '$argocd-vault:dex.authentik.clientId')
        self.assertNotIn('clientSecret', oidc)
        self.assertIs(oidc['enablePKCEAuthentication'], True)
        self.assertTrue(oidc['enableUserInfoGroups'])
        # URL comes from Vault via the PostSync hook, never a literal hostname in git
        self.assertNotIn('url', cm['data'])
        rbac = next(x for x in items if x['kind'] == 'ConfigMap'
                    and x['metadata']['name'] == 'argocd-rbac-cm')
        self.assertIn('g, ArgoCD Admins, role:admin', rbac['data']['policy.csv'])
        self.assertIn('g, ArgoCD Viewers, role:readonly', rbac['data']['policy.csv'])
        self.assertIn('g, homepage, role:readonly', rbac['data']['policy.csv'])
        vss = next(x for x in items if x['kind'] == 'VaultStaticSecret')
        self.assertEqual(vss['spec']['path'], 'core-services/argocd')
        self.assertEqual(vss['spec']['destination']['name'], 'argocd-vault')
        self.assertEqual(vss['spec']['destination']['labels']['app.kubernetes.io/part-of'], 'argocd')
        hook = next(x for x in items if x['kind'] == 'Job'
                    and x['metadata']['name'] == 'argocd-url-sync')
        self.assertEqual(hook['metadata']['annotations']['argocd.argoproj.io/hook'], 'PostSync')
        self.assertEqual(hook['spec']['template']['spec']['serviceAccountName'], 'argocd-server')

    def test_group_registers_argocd_in_core_services(self):
        apps = {a['metadata']['name']: a for a in docs(render(PARENT)) if a['kind'] == 'Application'}
        self.assertIn('argocd', apps)
        self.assertEqual(apps['argocd']['spec']['destination']['namespace'], 'core-services')
        self.assertEqual(apps['argocd']['spec']['source']['path'], 'charts/apps/core-services/argocd')
        self.assertEqual(apps['argocd']['metadata']['namespace'], 'core-services')
        self.assertIn({'group': '', 'kind': 'ConfigMap', 'name': 'argocd-cm',
                       'jsonPointers': ['/data/url']},
                      apps['argocd']['spec']['ignoreDifferences'])


if __name__ == '__main__':
    unittest.main()
