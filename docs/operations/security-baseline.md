# Security baseline

Custom application charts apply a small, safe container baseline:

- `privileged: false`
- `allowPrivilegeEscalation: false`
- `seccompProfile: RuntimeDefault`

The render test `tests/test_security_baseline.py` enforces this for every container, init container, and sidecar in the custom charts.

## Deliberate exceptions

The baseline does not force `runAsNonRoot`, fixed UID/GID values, or a read-only root filesystem. Several images intentionally start as root or a PUID/PGID service user, and applications need writable config, cache, or media paths. Those choices remain per-chart and must be verified against the image and data paths before changing.

`pgadmin` is an explicit exception: its image entrypoint invokes `sudo` to prepare its config, and `allowPrivilegeEscalation: false` prevents it from starting. Leave its security context at the image default and revisit if upstream removes that sudo step.

Frigate and Music Assistant use `hostNetwork` for discovery/NVR protocols and are documented in `docs/architecture.md`. Media and NVR disk-root hostPath mounts are read-only for the disk-identity guard; data mounts are read-write for workloads that write to them and read-only for Jellyfin and Plex. See `docs/operations/media-mount-identity.md`.

The upstream wrapper charts (`argocd`, `authentik`, `cert-manager`, `crowdsec`, `homelab-alm`, `traefik`, `vault`, `vault-secrets-operator`, and `grafana`) retain upstream security defaults rather than overriding them blindly. Changes there require checking the upstream values and the workload's runtime requirements.

NetworkPolicy design is intentionally deferred; custom charts currently carry no application NetworkPolicies.
