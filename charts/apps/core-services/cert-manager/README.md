# cert-manager

Installs the upstream cert-manager chart with CRDs and manages the `letsencrypt-cloudflare` ClusterIssuer. The issuer uses ACME DNS-01 through Cloudflare; the API token is read from the `cert-manager-cloudflare` Secret key `CF_DNS_API_TOKEN`, synced from Vault path `kv/core-services/cert-manager`.

## Failed issuance retry behavior

`values.yaml` sets:

```yaml
cert-manager:
  extraArgs:
    - --certificate-request-minimum-backoff-duration=5m
```

Let's Encrypt can return a false `404 urn:ietf:params:acme:error:malformed: Certificate not found` at ACME finalize because of read-replica lag. cert-manager treats that as a failed issuance and otherwise waits up to an hour before retrying. The 5-minute minimum keeps transient failures self-healing; retries still increase exponentially up to the configured maximum. See [certificate operations](../../../../docs/operations/certificate-operations.md) for diagnosis and recovery.

Do not delete cert-manager `Certificate` objects to force a retry unless you have read the runbook; `homelab-alm` owns application Certificates through its `CertificateRequest` custom resource.
