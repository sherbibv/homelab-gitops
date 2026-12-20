# Operations

Operational runbooks for this repository. Keep secret values, credentials, private keys, internal addresses, and domains out of these files; reference Vault paths and key names only where needed.

| Document | Purpose |
|---|---|
| [Backup and restore](backup-restore.md) | PBS full-VM recovery, media disk reattachment, and restore verification. |
| [Certificate operations](certificate-operations.md) | ACME issuance flow, Let's Encrypt finalize errors, cert-manager retry behavior, and recovery. |
| [Media mount identity](media-mount-identity.md) | Disk identity guards that prevent workloads from starting on an unmounted or swapped media filesystem. |
| [Release promotion](release-promotion.md) | Validation gates, `main` to `release` promotion, local verification, and protected-branch setup. |
| [Security baseline](security-baseline.md) | Container security-context baseline and documented exceptions. |
| [TVHeadend access control](tvheadend-access-control.md) | TVHeadend proxy/access-control layout and verification. |
| [Vault integration](vault.md) | Vault paths, key names, consumers, destination Secrets, and rotation behavior. |

Also see the [repository rules](../../AGENTS.md) and [architecture](../architecture.md).
