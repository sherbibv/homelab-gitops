# Vault to 1Password backup and restore

This is a metadata-only runbook. Never record secret values, unseal keys, root tokens, or item field values here.

## What runs

`charts/apps/core-services/vault-sync` runs a single Deployment in `core-services`:

- hourly (3600 s) it lists every path under `kv/metadata/` and compares the current KV v2 version/state;
- only when a path is new or its version changed does it read `kv/data/<path>` and create/update the matching item in the `homelab` 1Password vault;
- managed items are tagged `vault-sync` and titled with the exact Vault path (`core-services/authentik`, `domains`, ...); field labels equal the Vault keys;
- a path that is deleted or whose latest version is deleted/destroyed has its item archived (never hard-deleted);
- the job ignores items tagged `vault-bootstrap`;
- `Vault` remains the runtime source of truth; 1Password is a one-way logical backup/restore seed.

The job authenticates to Vault with Kubernetes auth using its ServiceAccount `core-services/vault-sync` and Vault role/policy `vault-sync` (read/list on `kv/metadata/*`, read on `kv/data/*`). It reads the 1Password write service-account token from the out-of-Git Secret `core-services/onepassword-sa-token-write` (key `token`).

## Bootstrap snapshot

Bootstrap material is not KV data and is not mirrored by the hourly loop. It lives in the item titled `vault-bootstrap` in the same vault, tagged `vault-bootstrap`, containing:

- `unseal_key_1` ... `unseal_key_5`, `unseal_threshold` (Shamir 5 shares, threshold 3);
- `root_token`;
- `policy_<name>` HCL for every non-system ACL policy;
- `role_<name>` JSON for every Kubernetes-auth role;
- `auth_kubernetes_config`.

Refresh it with a one-off run of the same script in `SYNC_MODE=snapshot-config`, supplying `VAULT_INIT_FILE` (the Vault init JSON) and/or `VAULT_ADMIN_TOKEN`. This is an operator action, not part of the hourly sync. Rebuild Vault's configuration from this item before restoring KV data.

## Restoring Vault after recreation

1. Restore/initialize the Vault StatefulSet and storage per `docs/operations/backup-restore.md`; unseal it with the shares from `vault-bootstrap`.
2. Recreate the KV mount, Kubernetes auth mount/config, audit device, the policies and Kubernetes-auth roles from `vault-bootstrap` and/or the `vault-config` chart.
3. Provide an administrative Vault token in a Secret named `vault-restore-token` (key `token`) in `core-services`.
4. Render and run the restore Job:

   ```bash
   helm template vault-sync charts/apps/core-services/vault-sync \
     --namespace core-services --set restore.enabled=true | kubectl apply -f -
   ```

   The Job reads every `vault-sync`-tagged item and writes its fields back to `kv/data/<item title>`. For `core-services/homelab-alm` it mints a fresh token with policy `homelab-alm` and writes it into the restored `VAULT_TOKEN` field, because an old Vault token value is meaningless in a recreated Vault.
5. Verify VSO/ALM sync and delete the `vault-restore-token` Secret and restore Job when done.

## Failure handling

- Transient Vault/1Password failures are logged without secret values and retried every 60 s; the ready file is only written after a successful pass.
- The job never modifies `vault-bootstrap`.
- If two `vault-sync` items share a title, the job logs a warning and skips that path; resolve the duplicate before expecting sync.
- A first deploy logs a full pass (all active paths); later passes log only changed paths.
