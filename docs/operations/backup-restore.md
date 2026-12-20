# Backup and restore

Backups are handled by PBS, not by in-cluster jobs. The supported recovery model is a full restore of the single-node k3s VM; the repository describes the desired Kubernetes state, but it does not recreate everything needed to boot a blank cluster.

## Backup boundary

A PBS backup of the k3s VM must include the VM disk that holds:

- the k3s datastore and control-plane state;
- the bootstrap Argo CD installation, including `argocd-secret` and the repository credential;
- Vault's data directory and unseal material used by the `vault-unseal` CronJob;
- `/srv/appdata`, which backs the static hostPath PVs and PVCs, including Vault, Authentik, databases, and application config;
- the static PV/PVC objects, namespaces, and other imperative bootstrap objects that survive with the cluster datastore.

Media and NVR data are separate mounts under `/mnt/media-1` and `/mnt/media-2`. Confirm that the PBS job includes those filesystems, or that they are deliberately excluded and protected another way; restoring the root disk alone does not restore them. The `verify-media-disks` init containers are designed to fail closed if a media mount is absent.

No in-cluster backup CronJobs or snapshot jobs are required in this model. Application charts should not add their own backup writers unless the PBS boundary changes.

## Restore

1. Restore the k3s VM and its disks from the PBS backup using the original VM identity and disk layout. Reattach the media/NVR disks before starting workloads that mount them.
2. On first boot, coordinate the restored Git state with Argo CD. Restored Applications track `release`; if the restored cluster is older than the current `release`, consider isolating the node or pausing automated sync until the application/database versions are checked. The root Application and Vault's sealed state are restored with the VM, so do not delete bootstrap objects before inspection.
3. Start the VM. Vault may come up sealed; the `vault-unseal` CronJob runs every two minutes and unseals it using the restored Secret. Check Vault status before troubleshooting consumers.
4. Verify the Kubernetes baseline:
   - all Applications are `Synced`/`Healthy`;
   - all PVCs are `Bound`;
   - all `Certificate` resources are `Ready`;
   - pods are `Running` and node pressure/disk space are healthy.
5. Verify the services themselves, not just Argo status: probe the published hosts (including one public host and one internal host), confirm Authentik/Argo CD sign-in, verify the media disks passed the identity guard, and check Vault-backed Secret syncs.
6. Confirm a fresh PBS backup completes after the restore and recovery work is finished.

## Restore drill

A backup that has never been restored is only a hypothesis. Periodically restore the k3s VM into an isolated location or test the documented restore steps without network access to production, verify the checks above, and record the result outside this repository. Keep PBS credentials, unseal material, and recovery artifact locations outside Git and outside the published application hostnames.
