# Traefik

Traefik is the cluster ingress controller and node load balancer. Application routes and TLS certificates come from `homelab-alm` `IngressRequest`/`CertificateRequest` resources; charts should not create raw Ingresses.

## Management dashboard

The dashboard is enabled by `dashboardEnabled` on `dashboardSubdomain` and restricted by `dashboardAllowList` at the middleware. Keep the allowlist to the actual LAN/tailnet ranges plus the pod and service networks in-cluster monitors call from; do not broaden it to generic RFC1918 or `0.0.0.0/0`. Do not publish the dashboard route publicly.

## Access controls and CrowdSec

- `allowList.localRanges` controls client ranges for internal-only and Cloudflare-or-LAN routes; keep the ranges in environment-specific values and avoid committing real internal ranges to a public repository.
- The CrowdSec bouncer key is injected by Vault Agent from `kv/data/core-services/crowdsec` key `BOUNCER_KEY_traefik`; application secrets stay out of Git.
- `middleware-security-headers` and `middleware-traffic-guard` implement security headers and rate limiting; review them with any route or middleware change.
- The HTTP entrypoint only redirects to HTTPS. Keep the internal dashboard entrypoint off the Service.
