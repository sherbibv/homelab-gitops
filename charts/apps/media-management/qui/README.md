# qui

qui runs with its built-in authentication. OIDC is disabled by default (`QUI__OIDC_ENABLED: "false"`) and the built-in login remains enabled unless explicitly disabled.

The current chart has no `VaultStaticSecret` for OIDC client values. If you enable OIDC in the future, add the `QUI__OIDC_*` environment values and a Vault-backed Secret (with a `VaultStaticSecret` and consumer wiring), keep the client credentials out of Git, and document the required keys in `docs/operations/vault.md`. Do not assume a Vault path exists just from this chart; enable the integration before storing credentials there.
