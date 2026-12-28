# external-secrets

External Secrets Operator (chart `external-secrets` 3.0.0 from
`https://charts.external-secrets.io`) plus the homelab 1Password wiring:

- `ClusterSecretStore/onepassword`: 1Password SDK provider, vault from
  `.Values.onepassword.vault` (`homelab`), authenticating with the
  service-account token Secret `.Values.onepassword.secretName`
  (namespace `.Values.onepassword.secretNamespace`, key `token`).
- `ClusterSecretStore/onepassword-write`: same vault/provider, authenticating with
  the write-enabled service-account token Secret
  `onepassword-sa-token-write` (used only by PushSecrets; pulls keep the
  read-only store/token).
- `ExternalSecret/homelab-domains` in `core-services` -> Secret
  `core-services/homelab-domains` with keys `homeDomain` and `publicDomain`,
  read from the 1Password item `homelab-domains`. This is the domain source
  for homelab-alm when `domainSource=secret`.

The service-account token Secret is a bootstrap credential created outside
Git (it cannot come from 1Password itself):

```bash
kubectl -n core-services create secret generic onepassword-sa-token \
  --from-literal=token='ops_...'
```

The upstream chart renders its CRDs through `templates/crds` with
`installCRDs: true`, so Argo CD installs them with the Application.
