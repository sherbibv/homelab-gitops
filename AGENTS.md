# Homelab GitOps — Agent Guide

## Architecture

Three-tier Argo CD app-of-apps layout:

1. `charts/master-app` registers service-group Applications.
2. `charts/app-of-apps/<group>` renders one Application per service.
3. `charts/apps/<group>/<service>` contains the workload chart.

Each service group maps to one namespace. Preserve this hierarchy; do not add umbrella charts that select workloads through a shared `app` or `profile` value.

## Chart conventions

Follow the existing chart conventions:

- `values.yaml` holds the image, namespace, routing, secret references, storage, and service ports.
- Chart-rendered environment belongs in `templates/configmap.yaml`.
- Configuration changes must use a pod-template checksum annotation for every ConfigMap the workload consumes.
- `templates/pv.yaml` and `templates/pvc.yaml` use `storageClass: manual` and an appdata path under `/srv/appdata/<namespace>/<service>`.
- `templates/ingress-request.yaml` and `templates/certificate-request.yaml` use homelab-alm resources; do not create raw Ingresses.
- Deployments default to `replicas: 1`, use explicit image tags, and pin `strategy: Recreate` for single-writer workloads.
- Use block-style YAML for values and handwritten manifests. Do not put credentials in Git.

## Deleting a group or service

- Remove the Application entry, its template and its chart first and let Argo prune the workloads. Only then adjust `spec.destinations` in `charts/master-app/templates/project.yaml`; removing a destination while an Application still targets it makes that Application `InvalidSpecError`, which stops its finalizer and leaves it terminating forever with the resources intact. Leaving an unused destination in place is fine.
- Argo does not own the namespace, hostPath data under `/srv/appdata`, Vault policies/roles/keys, or Authentik applications. Delete those explicitly after the Application is removed.

## Naming and file conventions

- Master group keys are lowerCamelCase (`mediaManagement`, `utilityServices`); the rendered Argo CD Application and namespace use the kebab-case namespace (`media-management`).
- App-of-apps keys are the application slug (`prowlarr`, `plex-auto-languages`, `paperless-ngx`). Do not wrap applications in a `migrated` or `apps` map.
- Each app has one entry file at `charts/app-of-apps/<group>/templates/<app>.yaml`.
- Each app chart uses one file per Kubernetes resource: `deployment.yaml`, `service.yaml`, `configmap.yaml`, `pv.yaml`, `pvc.yaml`, `ingress-request.yaml`, and `certificate-request.yaml`.
- Use `.Release.Name` for Kubernetes resource names. New charts use the `app.kubernetes.io/name` label and selector; do not introduce new `app:` labels.
- A `_helpers.tpl` belongs only in a chart that has a reusable template helper; do not add an empty helper file.

## Deployment safety

- New Applications must be disabled by default until their data and routes are verified. Registration must not start a second writer.
- Existing services remain the source of truth until a copy of their data has been verified.
- Never point a Kubernetes writer at a live data directory. Copy data, preserve ownership, and verify the copy before starting one destination writer.
- A copied running database is not a consistent backup. Stop the source or use an application-aware backup before cutover.
- Do not upgrade database or application versions during migration; use current source versions for the first cutover.
- Keep Vault optional per namespace. `vaultAuth.enabled` is false until the Kubernetes auth role and policy exist; enabling it must not overwrite existing secrets.
- Preserve GPU, media, and NVR device assignments unless a separately reviewed change explicitly moves them.

## Validation

From the repository root, with Helm, PyYAML, and network access for chart repositories:

```sh
bash ci/scripts/build-chart-dependencies.sh
HELM=helm python3 -m unittest discover -s tests -v
for chart in $(find charts -name Chart.yaml -printf '%h\n'); do helm lint "$chart"; done
git diff --check
```

Tests must render the actual charts. A passing test proves rendered resources, not application health, data integrity, or route behavior.

The full CI gate also scans secrets, validates schemas for the enabled hierarchy,
and checks deletions against a frozen release baseline. See
`docs/operations/release-promotion.md` for the validation and promotion workflow.
Applications select `release`; only a successful validation on `main` may promote
that ref. Verify live sources and exact promotion readback before claiming activation.

## Operating rules

- The deployment source is `release`. Merge reviewed changes into `main` and let successful CI promote the exact commit; do not edit `release` directly.
- Add services to `main` one at a time, and only after their source data and route plan are verified.
- Use a focused branch for each deployable service.
- Do not restart Tvheadend, change credentials, pass through the GPU, or alter media/NVR mounts without explicit confirmation.
