# Profilarr

The chart runs with local authentication by default (`AUTH: local`, `authType: local`) and reads `ORIGIN` from the `profilarr-vault` Secret. `ORIGIN` must match the browser-facing scheme and host; set it through the Vault workflow, not in Git. The chart does not currently wire OIDC client credentials; if you enable OIDC in the application, keep those credentials in Vault and document the keys in `docs/operations/vault.md`.

Configure connected services with their in-cluster Service names in Profilarr's application settings. Do not copy live endpoints or credentials into this README.
