# Homelab GitOps

GitOps configuration for a Kubernetes homelab managed with Helm and Argo CD. This is a personal homelab configuration and reference implementation, not a turnkey installer for an arbitrary cluster.

Inspired by [floryn08/homeserver-deployment](https://github.com/floryn08/homeserver-deployment).

## Repository layout

- `charts/master-app/` registers service groups.
- `charts/app-of-apps/` registers individual services.
- `charts/apps/` contains each service chart.
- `bootstrap/` contains cluster bootstrap resources.
- `ci/` contains validation policy and scripts.
- `docs/` contains architecture, conventions, and operational guidance.
- `tests/` contains render, policy, and safety tests.

## Deployment and recovery

The supported recovery path is a PBS full-VM restore of the k3s node; see [backup and restore](docs/operations/backup-restore.md). The repository is not a complete blank-cluster installer: Argo CD itself must already exist before `bootstrap/root-app.yaml` can register `charts/master-app`, and the core-services charts depend on platform components they install or reference (cert-manager, Vault/Vault Secrets Operator, homelab-alm). The Argo CD chart in `core-services` self-manages the existing installation after bootstrap.

Applications track `release`. Make changes on `main`; CI validates the change and promotes the tested revision before Argo CD deploys it. Do not edit `release` directly. See [release promotion](docs/operations/release-promotion.md).

## Safety

- Keep credentials, private keys, domains, external endpoint addresses, and recovery material out of Git. Internal LAN ranges and private CA bundles live in the platform charts; review them before sharing the repository.
- Do not start a second writer against live application data. Verify backups or copied data before cutover.
- Follow the service-removal order and ownership checks in `AGENTS.md`.

## Local checks

Requires Helm, PyYAML, and network access to fetch the chart repositories.

```sh
bash ci/scripts/build-chart-dependencies.sh
HELM=helm python3 -m unittest discover -s tests -v
for chart in $(find charts -name Chart.yaml -printf '%h\n'); do helm lint "$chart"; done
git diff --check
```

## Documentation

- [Repository rules](AGENTS.md)
- [Architecture](docs/architecture.md)
- [Conventions](docs/conventions.md)
- [Operations index](docs/operations/README.md)
- [Backup and restore](docs/operations/backup-restore.md)
- [Certificate operations](docs/operations/certificate-operations.md)
- [Media mount identity](docs/operations/media-mount-identity.md)
- [Release promotion](docs/operations/release-promotion.md)
- [Security baseline](docs/operations/security-baseline.md)
- [TVHeadend access control](docs/operations/tvheadend-access-control.md)
- [Vault integration](docs/operations/vault.md)
