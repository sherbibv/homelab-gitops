# Vault integration

Keep credentials, tokens, private keys, and domains out of Git. Charts and this document may name a secret, its Vault path, and its key names; secret values belong in the approved secret store.

This is a metadata-only inventory. Never record secret values, credential output, endpoint addresses, network mappings, account inventories, recovery keys, or recovery-artifact locations here. Recovery, policy administration, audit-device setup, and storage restoration belong in the restricted operator runbook.

## Adding or changing a consumer

1. Add or rotate the value through the approved Vault workflow.
2. Declare a `VaultStaticSecret` and the destination Secret name in the chart (or the Vault Agent/direct-read exception documented below).
3. Reference the Secret from the workload; configure refresh and rollout behavior when needed.
4. Update the inventory row below with path, key names, consumer, and destination.
5. Verify the sync and confirm the workload receives the expected keys without printing their values.

Use a least-privilege credential for routine writes. Never put tokens in commands, manifests, chat, or logs.

## Inventory

All KV items use the `kv` KV-v2 mount. Paths below are the Vault path after the mount (CLI form `kv/<path>`). Vault values are managed through the approved Vault workflow; unless noted, Vault Secrets Operator syncs the destination Secret with its default refresh interval.

| Consumer | Vault path | Key names | Destination | Sync / notes |
|---|---|---|---|---|
| `homelab-alm` ingress/certificate operator | `domains` | `homeDomain`, `publicDomain` | none | Direct operator read during `IngressRequest`/`CertificateRequest` reconciliation; charts reference it as `kv/data/domains`. |
| `cert-manager` Cloudflare DNS solver (`vault-config`) | `core-services/cert-manager` | `CF_DNS_API_TOKEN` | `cert-manager-cloudflare` | `VaultStaticSecret/cert-manager-cloudflare`; consumed by the Cloudflare issuer. |
| Traefik CrowdSec bouncer | `core-services/crowdsec` | `BOUNCER_KEY_traefik` | Vault Agent injected file in the Traefik pod | Vault Agent injection (`vault.hashicorp.com/role: traefik`); not a Kubernetes Secret. |
| CrowdSec DDNS whitelist | `core-services/crowdsec-ddns` | `DDNS_HOSTNAME` | `crowdsec-ddns-whitelist` | `VaultStaticSecret/crowdsec-ddns-whitelist`, `refreshAfter: 30s`; renders `ddns-whitelist.yaml`. Restart `ds/crowdsec-agent` after rotation because the file uses a `subPath` mount. |
| CrowdSec web UI (`crowdsec-ui`) | `core-services/crowdsec-web-ui` | `CROWDSEC_PASSWORD`, `CROWDSEC_URL`, `CROWDSEC_USER` | `crowdsec-web-ui-vault` | `VaultStaticSecret/vaultstaticsecret-crowdsec-web-ui`; injected with `envSecret`. |
| `external-services` endpoint controller | `core-services/external-targets` | `hermes`, `home-assistant`, `pbs`, `proxmox`, `termix`, `tvheadend`, `unifi` | `external-endpoint-addresses` | `VaultStaticSecret/external-endpoint-addresses`, `refreshAfter: 30s`; keys are logical target names, values remain in Vault. |
| `homelab-alm` controller | `core-services/homelab-alm` | `VAULT_TOKEN` | `homelab-alm` | `VaultStaticSecret/vaultstaticsecret-homelab-alm` from the vendored `homelab-alm` chart; used by the operator to read domain records. |
| Argo CD server/config | `core-services/argocd` | `ARGOCD_URL`, `dex.authentik.clientId`, `dex.authentik.issuer` | `argocd-vault` | `VaultStaticSecret/vaultstaticsecret-argocd`; rotates restart `Deployment/argocd-server`. |
| Authentik server/worker | `core-services/authentik` | `AUTHENTIK_EMAIL__FROM`, `AUTHENTIK_EMAIL__HOST`, `AUTHENTIK_EMAIL__PASSWORD`, `AUTHENTIK_EMAIL__PORT`, `AUTHENTIK_EMAIL__USERNAME`, `AUTHENTIK_EMAIL__USE_TLS`, `AUTHENTIK_SECRET_KEY` | `authentik-vault` | `VaultStaticSecret/vaultstaticsecret-authentik`; rotates restart `authentik-server` and `authentik-worker`. DB credentials are read from `authentik-postgresql-vault` (`POSTGRES_USER`/`POSTGRES_PASSWORD`). |
| Authentik PostgreSQL | `core-services/authentik-postgresql` | `POSTGRES_DB`, `POSTGRES_PASSWORD`, `POSTGRES_USER` | `authentik-postgresql-vault` | `VaultStaticSecret/vaultstaticsecret-authentik-postgresql`; injected into PostgreSQL and referenced explicitly by Authentik server/worker; rotates restart `authentik-postgresql`. |
| PgAdmin | `core-services/pgadmin` | `PGADMIN_DEFAULT_EMAIL`, `PGADMIN_DEFAULT_PASSWORD` | `pgadmin-vault` | `VaultStaticSecret/vaultstaticsecret-pgadmin`; injected with `envSecret`. |
| Frigate | `home-automation/frigate` | `FRIGATE_C125_HOST`, `FRIGATE_C260_HOST`, `FRIGATE_CAM_PASSWORD`, `FRIGATE_CAM_USER`, `FRIGATE_HOMEKIT_PAIRING`, `FRIGATE_HOMEKIT_PIN`, `FRIGATE_TAPO_PASSWORD` | `frigate-vault` | `VaultStaticSecret/vaultstaticsecret-frigate`; injected with `envSecret`. |
| Plex Auto Languages | `media-management/plex-auto-languages` | `PLEX_TOKEN`, `PLEX_URL` | `plex-auto-languages-vault` | `VaultStaticSecret/vaultstaticsecret-plex-auto-languages`; injected with `envSecret`. |
| Profilarr | `media-management/profilarr` | `ORIGIN` | `profilarr-vault` | `VaultStaticSecret/vaultstaticsecret-profilarr`; injected with `envSecret`. |
| Hermes Chromium | `utility-services/hermes-chromium` | `CHROMIUM_REMOTE_DEBUGGING`, `SECURE_CONNECTION`, `WEB_AUTHENTICATION_PASSWORD` | `hermes-chromium-vault` | `VaultStaticSecret/vaultstaticsecret-hermes-chromium`; injected with `envSecret`. |
| Homepage | `utility-services/homepage` | `HOMEPAGE_ALLOWED_HOSTS`, `HOMEPAGE_VAR_ARGOCD_KEY`, `HOMEPAGE_VAR_AUTOBRR_KEY`, `HOMEPAGE_VAR_BAZARR_KEY`, `HOMEPAGE_VAR_CHANGEDETECTION_KEY`, `HOMEPAGE_VAR_CLUSTER_DOMAIN`, `HOMEPAGE_VAR_HOME_ASSISTANT_KEY`, `HOMEPAGE_VAR_NEXTDNS_ID`, `HOMEPAGE_VAR_PAPERLESS_NGX_KEY`, `HOMEPAGE_VAR_PUBLIC_DOMAIN`, `HOMEPAGE_VAR_QUI_KEY`, `HOMEPAGE_VAR_RADARR_KEY`, `HOMEPAGE_VAR_SEERR_KEY`, `HOMEPAGE_VAR_SONARR_KEY`, `HOMEPAGE_VAR_SPEEDTEST_KEY`, `HOMEPAGE_VAR_TAUTULLI_KEY` | `homepage-vault` | `VaultStaticSecret/vaultstaticsecret-homepage`; whole Secret injected with `envSecret`. |
| Paperless-ngx | `utility-services/paperless-ngx` | `PAPERLESS_ALLOWED_HOSTS`, `PAPERLESS_CSRF_TRUSTED_ORIGINS`, `PAPERLESS_DBHOST`, `PAPERLESS_REDIS`, `PAPERLESS_SECRET_KEY`, `PAPERLESS_URL` | `paperless-ngx-vault` | `VaultStaticSecret/vaultstaticsecret-paperless-ngx`; `PAPERLESS_DBPASS` is mapped explicitly from `postgres-paperless-ngx-vault` key `POSTGRES_PASSWORD`. |
| Paperless-ngx PostgreSQL | `utility-services/postgres-paperless-ngx` | `POSTGRES_DB`, `POSTGRES_PASSWORD`, `POSTGRES_USER` | `postgres-paperless-ngx-vault` | `VaultStaticSecret/vaultstaticsecret-postgres-paperless-ngx`; injected into PostgreSQL and supplies `PAPERLESS_DBPASS` to Paperless-ngx. |
| Speedtest Tracker | `utility-services/speedtest-tracker` | `app-key`, `app-url`, `database-password`, `database-username` | `speedtest-tracker-vault` | `VaultStaticSecret/vaultstaticsecret-speedtest-tracker`; destination configured as `speedtest-tracker-vault`. |

## Rotation, restart, and least exposure

Chart-managed VaultStaticSecret destinations set `destination.transformation.excludeRaw: true`, so VSO does not add its `_raw` blob to the Kubernetes Secret (the CrowdSec DDNS secret uses an explicit transformation with the same setting). The vendored `homelab-alm` chart's own VaultStaticSecret does not set it.

Chart-managed secret-consuming Deployments/DaemonSets are listed in `rolloutRestartTargets`; VSO restarts them when Vault data changes. `cert-manager-cloudflare` intentionally has no restart target because cert-manager reads the Secret when issuing. The vendored `homelab-alm` chart manages its own VaultStaticSecret outside these templates and declares no `rolloutRestartTargets`.

Database credentials have one Vault source of truth: Authentik server/worker read `POSTGRES_USER`/`POSTGRES_PASSWORD` from `authentik-postgresql-vault`, and Paperless-ngx maps `PAPERLESS_DBPASS` from `postgres-paperless-ngx-vault`. Changing a database password in Vault only updates Kubernetes env/Secret; rotate the corresponding PostgreSQL role (`ALTER ROLE`) and restart the consumers as part of the same maintenance window.

## Out of scope

The following are bootstrap/recovery material rather than Vault KV inventory and stay in the restricted operator runbook, not this repository:

- Vault initialization/root tokens, unseal keys, and recovery material;
- Argo CD bootstrap credentials and repository credentials;
- external endpoint addresses and domain values (only their logical target names appear in the inventory above).

The disabled `monitoring` group contains Vault wiring templates (for example Grafana) that are not provisioned in the live cluster; add an inventory row if that group is enabled.
