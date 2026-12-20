# Conventions

The chart tree has three layers. Each layer has one responsibility; configuration placed in the wrong layer is a defect.

## 1. `charts/master-app`

Creates one Application per service group and nothing else.

## 2. `charts/app-of-apps/<group>`

Creates one Application per service in that namespace.

Group `values.yaml` holds shared settings and one entry per application:

```yaml
repoUrl: "<repository-url>"
project: "<project>"
argocdNamespace: "<argocd-namespace>"
targetRevision: release
server: "<cluster-api-server>"
namespace: "<namespace>"

syncPolicy:
  automated:
    prune: true

exampleApp:
  enabled: true
  path: charts/apps/<group>/<service>
```

An application entry contains only `enabled` and `path`. Configuration belongs in the chart's own `values.yaml`; entries containing `values:`, `workload:`, or `defaultEnv:` place configuration in the wrong layer.

The group `enabled` flag is the repository's only application switch. Setting it to `false` prevents the Application from being created, allowing chart changes to merge without deploying a workload. Individual charts do not gate their own contents; a second switch would not be visible in the Application list.

Each application has its own template using the same structure:

```yaml
{{- $name := "itTools" }}
{{- $config := index .Values $name }}
{{- if $config.enabled }}
---
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: it-tools
  namespace: {{ .Values.argocdNamespace }}
  finalizers:
    - resources-finalizer.argocd.argoproj.io
spec:
  project: {{ .Values.project }}
  destination:
    namespace: {{ .Values.namespace }}
    server: {{ .Values.server }}
  source:
    repoURL: {{ .Values.repoUrl }}
    targetRevision: {{ .Values.targetRevision }}
    path: {{ $config.path }}
  syncPolicy:
    automated:
      prune: {{ .Values.syncPolicy.automated.prune }}
{{- end }}
```

## 3. `charts/apps/<group>/<service>`

Each service has one chart containing all of its configuration.

`values.yaml` follows this key order:

```yaml
namespace: utility-services
image: ...
envSecret: <name>-vault # only when the app reads a Vault secret
ingress:
  domainKey: homeDomain # never a hostname
  subdomain: it-tools
  tlsSecretName: it-tools-tls
  issuerName: letsencrypt-cloudflare
```

Charts do not gate on `enabled`. CI enforces one object per file, the key order above, and dependencies declared by wrapper charts.

`templates/` contains one object per file, or one set of objects that only makes sense together, such as a Deployment and Service, an RBAC pair, or a dashboard middleware, certificate, and route. Files are named after their contents:

| File | Object |
| --- | --- |
| `deployment.yaml` / `statefulset.yaml` | Workload |
| `service.yaml` | Service |
| `configmap.yaml` | Non-secret environment |
| `ingress-request.yaml` | `IngressRequest` (hostname from ALM, never spelled out) |
| `certificate-request.yaml` | `CertificateRequest` |
| `vault-static-secret.yaml` | `VaultStaticSecret` when the app has secrets |
| `pv.yaml` + `pvc.yaml` | Storage on `storageClass: manual` |

Two route value shapes are supported: `ingress:` and `host:` plus `secrets:`. Do not migrate between them solely for style.

`vaultPath` defaults to `kv/data/domains`.

Workloads and Services are named `{{ .Release.Name }}`, which is the Application name, so renaming an application renames its objects. Shared or explicitly referenced objects keep literal names such as `ClusterIssuer/letsencrypt-cloudflare`, `ConfigMap/backend-cas`, `Middleware/bouncer`, and `<app>-ingress`. Routes request `subdomain` and `domainKey` from ALM, and application URLs come from Vault.

### Vault key naming

`vault` in `core-services` refers to the **Vault Application** (`path`, `enabled`). `vaultAuth` in other groups contains the namespace wiring: `url`, `authType`, `mount`, `role`, and the templates that render a `VaultConnection` and `VaultAuth` for ServiceAccount `<namespace>-sa`.

## Comments

Comments should be one short line explaining a non-obvious constraint. They should not record history, incidents, or where a value came from. When a rule matters, enforce it in CI rather than relying on a comment.
