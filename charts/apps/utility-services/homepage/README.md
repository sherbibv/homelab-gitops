# Homepage

Homepage provides the homelab dashboard. The dashboard definition lives in `templates/configmap.yaml`; chart settings and persistence live in `values.yaml`.

## Vault variables

The workload injects `homepage-vault` from `kv/utility-services/homepage`. Keep these values in Vault, not in the ConfigMap:

- `HOMEPAGE_ALLOWED_HOSTS`
- `HOMEPAGE_VAR_CLUSTER_DOMAIN`
- `HOMEPAGE_VAR_PUBLIC_DOMAIN`
- `HOMEPAGE_VAR_NEXTDNS_ID`
- Service/API keys such as `HOMEPAGE_VAR_*_KEY`; see `docs/operations/vault.md` for the current key names.

Templates reference Vault values with Homepage's `{{ "{{HOMEPAGE_VAR_*}}" }}` syntax. For example, a bookmark href uses the ingress domain variable, while a widget uses a cluster Service DNS name.

## Links vs widgets

- **Bookmark `href`** is opened by the browser, so it must use a browser-resolvable ingress hostname built from `HOMEPAGE_VAR_CLUSTER_DOMAIN` (or the public domain variable where applicable).
- **Widget `url`** is fetched by Homepage inside the cluster, so use the Service DNS name such as `http://<service>.<namespace>.svc.cluster.local:<port>`. Do not use a private IP from another node or a browser-only hostname for a widget. The Uptime Kuma widget also needs the published status-page `slug` (the path segment after `/status/`), which lives in Uptime Kuma's database rather than in this chart; verify the status page exists before changing the slug.

## Storage

The chart persists Homepage data on a `manual` PVC under the configured appdata path. Review `values.yaml` before changing the claim or host path.
