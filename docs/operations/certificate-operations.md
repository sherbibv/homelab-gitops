# Certificate operations

`homelab-alm` turns a chart's `CertificateRequest`/`IngressRequest` into a cert-manager `Certificate` (using the `letsencrypt-cloudflare` ClusterIssuer for production certificates). cert-manager creates a `CertificateRequest`, an ACME `Order`, and a DNS-01 `Challenge`, then writes the signed certificate into the configured Kubernetes Secret.

## Why a certificate change can appear stuck

When a certificate's SAN/hostname changes, cert-manager creates a new `CertificateRequest` and ACME order. Let's Encrypt can return a false `404 urn:ietf:params:acme:error:malformed: Certificate not found` when finalizing the order, even though the DNS-01 challenge is already valid. This is a known Let's Encrypt read-replica lag issue, not a DNS or issuer configuration problem.

cert-manager treats that 4xx as a failed issuance. Its default minimum retry backoff is **1 hour**, so the Certificate can remain `Ready=False`/`Issuing=False` for up to an hour before retrying automatically. Deleting the failed request or the Certificate is not required and can make recovery harder.

## Current configuration

`charts/apps/core-services/cert-manager/values.yaml` sets:

```yaml
cert-manager:
  extraArgs:
    - --certificate-request-minimum-backoff-duration=5m
```

The flag is supported by cert-manager >= 1.20 (the chart runs v1.21.3). After a transient ACME failure, cert-manager creates a fresh order after about five minutes and the Certificate becomes Ready.

## Inspecting and recovering

```sh
kubectl -n <namespace> get certificates.cert-manager.io,certificaterequests.cert-manager.io,orders.acme.cert-manager.io,challenges.acme.cert-manager.io -o wide
```

If the order shows the false 404 at finalize but the Challenge is valid, **wait for the automatic retry** (up to about five minutes). If an immediate retry is needed, use the cert-manager CLI when available:

```sh
cmctl renew <certificate-name> -n <namespace>
```

Do not delete the Kubernetes TLS Secret. Avoid deleting a cert-manager `Certificate` managed by `homelab-alm`: ALM owns it through its `CertificateRequest` custom resource and does not automatically recreate a deleted child Certificate until its own CR is reconciled. If that has already happened, trigger an ALM reconcile by changing an annotation on the ALM `CertificateRequest` (or waiting for its next reconciliation), rather than recreating the Certificate by hand.
