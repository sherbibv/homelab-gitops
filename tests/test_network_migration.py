import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
CORE = ROOT / 'charts/apps/core-services'
UTIL = ROOT / 'charts/apps/utility-services'
PARENT = ROOT / 'charts/app-of-apps/core-services'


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


def deploy(items, name):
    return next(d for d in items if d['kind'] == 'Deployment' and d['metadata']['name'] == name)



def repo(image):
    """Compare image repositories only; tags are managed by Renovate."""
    return image.split("@")[0].rsplit(":", 1)[0]

class NetworkMigrationTests(unittest.TestCase):
    def test_leaf_charts_render_without_a_switch(self):
        for chart in (CORE / 'crowdsec', CORE / 'crowdsec-ui'):
            with self.subTest(chart=chart.name):
                self.assertTrue(docs(render(chart)))

    def test_authentik_wraps_upstream_chart(self):
        # Argo renders this chart under the release name 'authentik'
        r = subprocess.run([HELM, 'template', 'authentik', str(CORE / 'authentik'),
                            '--namespace', 'core-services'], capture_output=True, text=True)
        items = docs(r)
        by = {(x['kind'], x['metadata']['name']) for x in items}
        # server/worker come from the upstream authentik chart dependency
        self.assertIn(('Deployment', 'authentik-server'), by)
        self.assertIn(('Deployment', 'authentik-worker'), by)
        # This cluster runs its own PostgreSQL workload; authentik uses PostgreSQL
        # for cache, tasks, and locks, so Redis is not deployed.
        self.assertIn(('Deployment', 'authentik-postgresql'), by)
        self.assertNotIn(('Deployment', 'authentik-redis'), by)
        pg = next(x for x in items if (x['kind'], x['metadata']['name']) == ('Deployment', 'authentik-postgresql'))
        self.assertEqual(pg['spec']['template']['spec']['volumes'][0]['persistentVolumeClaim']['claimName'], 'authentik-postgresql-pgdata')
        # secrets come from Vault, access control from the blueprint
        self.assertIn(('VaultStaticSecret', 'vaultstaticsecret-authentik'), by)
        self.assertIn(('ConfigMap', 'authentik-access-control'), by)
        ingress = next(x for x in items if x['kind'] == 'IngressRequest'
                       and x['metadata']['name'] == 'authentik')
        self.assertEqual(ingress['spec']['serviceName'], 'authentik-server')
        self.assertEqual(ingress['spec']['subdomain'], 'auth')
        self.assertEqual([m['name'] for m in ingress['spec']['middlewares']],
                         ['authentik-client-ip', 'authentik-oidc-token-slash'])
        token_mw = next(x for x in items if x['kind'] == 'Middleware'
                        and x['metadata']['name'] == 'authentik-oidc-token-slash')
        self.assertEqual(token_mw['spec']['replacePathRegex'], {
            'regex': '^/application/o/token$',
            'replacement': '/application/o/token/',
        })
        public_ingress = next(x for x in items if x['kind'] == 'IngressRequest'
                              and x['metadata']['name'] == 'authentik-public')
        self.assertNotIn('authentik-oidc-token-slash',
                         [m['name'] for m in public_ingress['spec']['middlewares']])
        # the upstream server service exposes the port the route expects
        svc = next(x for x in items if (x['kind'], x['metadata']['name']) == ('Service', 'authentik-server'))
        self.assertEqual(svc['spec']['ports'][0]['name'], 'http')
        server = next(x for x in items if (x['kind'], x['metadata']['name']) == ('Deployment', 'authentik-server'))
        env = {e['name']: e for e in server['spec']['template']['spec']['containers'][0]['env']}
        for key in ('AUTHENTIK_EMAIL__HOST', 'AUTHENTIK_EMAIL__PORT', 'AUTHENTIK_EMAIL__USE_TLS',
                    'AUTHENTIK_EMAIL__USERNAME', 'AUTHENTIK_EMAIL__FROM'):
            self.assertEqual(env[key]['valueFrom']['secretKeyRef'], {'name': 'authentik-vault', 'key': key})
        # Secrets are loaded from mounted files (authentik supports file:// values).
        self.assertEqual(env['AUTHENTIK_EMAIL__PASSWORD']['value'],
                         'file:///run/secrets/authentik/AUTHENTIK_EMAIL__PASSWORD')
        self.assertEqual(env['AUTHENTIK_SECRET_KEY']['value'],
                         'file:///run/secrets/authentik/AUTHENTIK_SECRET_KEY')
        self.assertEqual(env['AUTHENTIK_POSTGRESQL__PASSWORD']['value'],
                         'file:///run/secrets/authentik-postgresql/POSTGRES_PASSWORD')
        for key in ('AUTHENTIK_EMAIL__PASSWORD', 'AUTHENTIK_SECRET_KEY'):
            self.assertNotIn('valueFrom', env[key])
        server_mounts = {m['name']: m['mountPath'] for m in server['spec']['template']['spec']['containers'][0]['volumeMounts']}
        self.assertEqual(server_mounts['authentik-secrets'], '/run/secrets/authentik')
        self.assertEqual(server_mounts['authentik-postgresql-secrets'], '/run/secrets/authentik-postgresql')
        pg_env = {e['name']: e for e in pg['spec']['template']['spec']['containers'][0]['env']}
        self.assertEqual(pg_env['POSTGRES_PASSWORD_FILE']['value'],
                         '/run/secrets/authentik-postgresql/POSTGRES_PASSWORD')

    def test_crowdsec_matches_live(self):
        # The chart wraps the upstream CrowdSec chart; the agent and LAPI are its
        # workloads, and all inputs are rendered from chart values.
        items = docs(render(CORE / 'crowdsec', {'enabled': True}))
        by = {(x['kind'], x['metadata']['name']) for x in items}
        self.assertIn(('Deployment', 'crowdsec-lapi'), by)
        self.assertIn(('DaemonSet', 'crowdsec-agent'), by)
        lapi_doc = deploy(items, 'crowdsec-lapi')
        lapi = lapi_doc['spec']['template']['spec']
        self.assertEqual(repo(lapi['containers'][0]['image']), repo('crowdsecurity/crowdsec:v1.8.3'))
        # sqlite on a ReadWriteOnce claim: the LAPI must never overlap itself.
        self.assertEqual(lapi_doc['spec']['strategy'], {'type': 'Recreate'})

        # Detection: the agent tails pod logs, one stream per source, so there is no
        # shared access-log file to own, rotate, or silently stop writing.
        acquis = next(x for x in items
                      if (x['kind'], x['metadata']['name']) == ('ConfigMap', 'acquis-configmap'))
        streams = {doc['labels']['program']: doc['filenames']
                   for doc in yaml.safe_load_all(acquis['data']['acquis.yaml']) if doc}
        self.assertEqual(set(streams), {'traefik', 'authentik', 'plex'})
        self.assertIn('/var/log/containers/authentik-server-*_core-services_*.log', streams['authentik'])
        self.assertIn('/var/log/containers/traefik-*_core-services_*.log', streams['traefik'])
        self.assertIn('/var/log/containers/plex-*_media-services_*.log', streams['plex'])
        agent = next(x for x in items
                     if (x['kind'], x['metadata']['name']) == ('DaemonSet', 'crowdsec-agent'))['spec']['template']['spec']
        self.assertEqual(next(v for v in agent['volumes'] if v['name'] == 'varlog')['hostPath']['path'], '/var/log')
        self.assertTrue(next(m for m in agent['containers'][0]['volumeMounts']
                             if m['name'] == 'varlog')['readOnly'])

        # The existing DB claim preserves decisions and bouncer keys across upgrades.
        self.assertEqual(next(v for v in lapi['volumes'] if v['name'] == 'crowdsec-db')
                         ['persistentVolumeClaim']['claimName'], 'crowdsec-db')
        self.assertEqual(next(m for m in lapi['containers'][0]['volumeMounts']
                              if m['name'] == 'crowdsec-db')['mountPath'], '/var/lib/crowdsec/data')

        # The ban profile and DDNS allowlist are chart-managed values, not files
        # edited directly on the volume.
        profiles = next(x for x in items
                        if (x['kind'], x['metadata']['name']) == ('ConfigMap', 'crowdsec-profiles'))
        self.assertIn('duration: 4h', profiles['data']['profiles.yaml'])
        # The DDNS allowlist is rendered from Vault: the hostname is a Vault secret,
        # so the chart carries a placeholder and mounts the rendered file.
        vss = next(x for x in items if x['kind'] == 'VaultStaticSecret')
        self.assertEqual(vss['metadata']['name'], 'crowdsec-ddns-whitelist')
        self.assertEqual(vss['metadata']['namespace'], 'core-services')
        # Its own Vault path, deliberately: VSO copies every key of the path it
        # reads, and the app's path also holds the bouncer credential.
        self.assertEqual(vss['spec']['path'], 'core-services/crowdsec-ddns')
        self.assertNotEqual(vss['spec']['path'], 'core-services/crowdsec')
        transformation = vss['spec']['destination']['transformation']
        # the bouncer key sits at the same Vault path and must not be copied here
        self.assertTrue(transformation['excludeRaw'])
        template = transformation['templates']['ddns-whitelist.yaml']['text']
        self.assertIn('{{ .Secrets.DDNS_HOSTNAME }}', template)
        self.assertIn('LookupHost(', template)
        self.assertIn('evt.Overflow.Alert.Source.IP', template)
        self.assertEqual(next(v for v in agent['volumes'] if v['name'] == 'ddns-whitelist')
                         ['secret']['secretName'], 'crowdsec-ddns-whitelist')
        self.assertEqual(next(m for m in agent['containers'][0]['volumeMounts'] if m['name'] == 'ddns-whitelist'),
                         {'name': 'ddns-whitelist', 'readOnly': True, 'subPath': 'ddns-whitelist.yaml',
                          'mountPath': '/etc/crowdsec/postoverflows/s01-whitelist/ddns-whitelist.yaml'})
        # and nothing in this chart may name a dynamic-DNS host again
        self.assertNotIn('go.ro', yaml.safe_dump(items))

        # The bouncer left the entrypoint chain: it rides the public routes, so a
        # banned address still reaches the internal *.k8s names.
        tpod = next(d for d in docs(render(CORE / 'traefik')) if d['kind'] == 'Deployment')['spec']['template']['spec']
        tcontainer = tpod['containers'][0]
        chain = next(a for a in tcontainer['args'] if 'entrypoints.websecure.http.middlewares' in a)
        self.assertNotIn('core-services-bouncer@kubernetescrd', chain)
        self.assertIn('core-services-cloudflare-or-lan@kubernetescrd', chain)
        self.assertIn('core-services-body-limit@kubernetescrd', chain)
        self.assertNotIn('--accesslog.filepath', ' '.join(tcontainer['args']))
        self.assertEqual([v for v in tpod['volumes'] if v['name'] == 'traefik-logs'], [])
        # ... but the plugin stays declared, because those public routes need it
        self.assertIn('github.com/maxlerebourg/crowdsec-bouncer-traefik-plugin', ' '.join(tcontainer['args']))
        # and the plugin keeps its in-cluster name and key file
        mw = next(x for x in items if (x['kind'], x['metadata']['name']) == ('Middleware', 'bouncer'))
        plugin = mw['spec']['plugin']['bouncer']
        self.assertEqual(plugin['crowdsecLapiHost'], 'crowdsec.core-services:8080')
        self.assertEqual(plugin['crowdsecLapiKeyFile'], '/vault/secrets/crowdsec-bouncer-key')
        # The plugin only reads X-Forwarded-For from proxies it trusts. Without
        # this it compares decisions against the Cloudflare edge address, so a
        # decision for a real visitor never fires - and it must stay identical to
        # the list Traefik itself trusts, or the two disagree about the client.
        traefik_trusted = yaml.safe_load((CORE / 'traefik/values.yaml').read_text()) \
            ['traefik']['ports']['websecure']['forwardedHeaders']['trustedIPs']
        self.assertEqual(plugin['forwardedHeadersTrustedIPs'], traefik_trusted)
        # LAN and the pod network bypass the bouncer entirely.
        self.assertIn('10.69.0.0/16', plugin['clientTrustedIPs'])
        # the alias Service keeps that name stable over the upstream chart's pods
        svc = next(x for x in items if (x['kind'], x['metadata']['name']) == ('Service', 'crowdsec'))
        self.assertEqual(svc['spec']['selector'], {'k8s-app': 'crowdsec', 'type': 'lapi', 'version': 'v1'})

        ui = docs(render(CORE / 'crowdsec-ui', {'enabled': True}))
        self.assertEqual(repo(deploy(ui, 'crowdsec-web-ui')['spec']['template']['spec']['containers'][0]['image']),
                         repo('ghcr.io/theduffman85/crowdsec-web-ui:2026.12.3'))

    def test_bouncer_rides_public_routes_only(self):
        # Enforcement is per route: public names carry the bouncer, internal
        # *.k8s names do not, and the external (IP-pinned) hosts follow the same
        # rule through their hand-written IngressRoute.
        def ingress(items, name):
            return next(x for x in items if x['kind'] == 'IngressRequest' and x['metadata']['name'] == name)

        def mw_names(spec):
            return [m['name'] for m in (spec.get('middlewares') or [])]

        for chart, public, internal in (
            (CORE / 'external-services', 'tvheadend-public', 'tvheadend'),
            (ROOT / 'charts/apps/media-services/plex', 'plex-public', 'plex'),
            (ROOT / 'charts/apps/media-management/seerr', 'seerr-public', 'seerr'),
        ):
            with self.subTest(chart=chart.name):
                items = docs(render(chart, {'enabled': True}))
                self.assertEqual(mw_names(ingress(items, public)['spec']), ['bouncer'])
                self.assertEqual(mw_names(ingress(items, internal)['spec']), [])
                self.assertEqual(ingress(items, public)['spec']['middlewares'][0]['namespace'], 'core-services')

        ext = docs(render(CORE / 'external-services', {'enabled': True}))
        routes = {x['metadata']['name']: x for x in ext if x['kind'] == 'IngressRoute'}
        for name, expected in (('proxmox-public-pinned', ['bouncer']), ('proxmox-internal-pinned', [])):
            with self.subTest(route=name):
                self.assertEqual(mw_names(routes[name]['spec']['routes'][0]), expected)
        # PBS is deliberately internal-only: no public route and no public certificate.
        # Re-adding 'public' to its names list in values.yaml fails here first.
        self.assertIn('pbs-internal-pinned', routes)
        self.assertNotIn('pbs-public-pinned', routes)
        certs = {x['metadata']['name'] for x in ext if x['kind'] == 'CertificateRequest'}
        self.assertIn('pbs-internal-certificaterequest', certs)
        self.assertNotIn('pbs-public-certificaterequest', certs)

    def test_group_registers_security_apps_as_applications(self):
        items = docs(render(PARENT))
        apps = {a['metadata']['name']: a for a in items if a['kind'] == 'Application'}
        expected = {
            'authentik': 'charts/apps/core-services/authentik',
            'crowdsec': 'charts/apps/core-services/crowdsec',
            'crowdsec-ui': 'charts/apps/core-services/crowdsec-ui',
            'pgadmin': 'charts/apps/core-services/pgadmin',
        }
        for name, path in expected.items():
            with self.subTest(app=name):
                self.assertIn(name, apps)
                app = apps[name]
                self.assertEqual(app['spec']['destination']['namespace'], 'core-services')
                self.assertEqual(app['spec']['source']['path'], path)
                self.assertNotIn('helm', app['spec']['source'])

    def test_utility_group_owns_flaresolverr(self):
        util = ROOT / 'charts/app-of-apps/utility-services'
        apps = {a['metadata']['name']: a for a in docs(render(util)) if a['kind'] == 'Application'}
        self.assertIn('flaresolverr', apps)
        self.assertEqual(apps['flaresolverr']['spec']['source']['path'], 'charts/apps/utility-services/flaresolverr')
        self.assertNotIn('pgadmin', apps)
        self.assertNotIn('netronome', apps)
        self.assertNotIn('netbootxyz', apps)


if __name__ == '__main__':
    unittest.main()
