# External Services

Publishes services running outside the cluster (Proxmox, PBS, TVHeadend, UniFi, Home Assistant, Termix, and Hermes) on `<name>.k8s.<homeDomain>` with a TLS certificate for each host. Backend addresses are stored in Vault; a target with `names: [internal]` is not exposed publicly. Targets reached by IP can pin `serverName` and use `backendCAs` for a private CA.

## Configuration

```text
kv/core-services/external-targets
  proxmox=...  pbs=...  tvheadend=...  home-assistant=...
  unifi=...  termix=...  hermes=...
```

Two resources translate Vault data into working routes:

| Resource | Role |
| --- | --- |
| `VaultStaticSecret/external-endpoint-addresses` | Syncs the Vault keys into a Secret of the same name every 30 seconds. |
| `Deployment/external-endpoint-sync` | Reads `/addresses/<name>` and `/spec/<name>` and upserts an `EndpointSlice` named after the target. |

The `EndpointSlice` allows the selector-less Service to resolve; Kubernetes does not create one automatically.

## Adding a target

1. Add the target to `values.yaml` with `name`, `port`, `scheme`, `names`, and optional `serverName`, `insecure`.
   - Use `names: [internal]` for a LAN/tailnet-only service; use `[public, internal]` only when the service should be internet-facing.
   - Set `serverName` when the backend is reached by IP and requires TLS SNI/hostname verification (for example a Proxmox/PBS endpoint).
   - `insecure: true` skips backend certificate verification and should be limited to appliances that cannot present a trusted certificate.
2. Write its address to Vault using a least-privilege operator workflow. Updating the target map replaces the whole key set.
3. If a backend uses a private CA, provide its CA bundle through `backendCAs` from an environment-specific overlay or Secret-backed mechanism; do not commit real CA trust material to a public repository.
4. Merge to `main` and let CI promote the validated revision to `release`; VSO reconciles the changed keys within 30 seconds.

No reconciler restart is required; it re-reads the mounted Secret on every pass.

## Operational notes

- The reconciler owns the EndpointSlices, so Argo CD does not diff them. Deleted slices are recreated within 30 seconds.
- Certificates count against the Let's Encrypt limit for `<homeDomain>` (50 per 7 days). Adding several hosts at once can exhaust it; failures appear as `429 rateLimited` on the `CertificateRequest`.
