# Paperless-ngx

This chart runs Paperless-ngx, PostgreSQL, and Redis from the component map in `values.yaml`.

## Storage

Provision the six claims named in `values.yaml` before enabling the workload:

- `paperless-ngx-data`, `paperless-ngx-media`, `paperless-ngx-export`, `paperless-ngx-consume`
- `postgres-paperless-ngx-pgdata`, `redis-paperless-ngx-redis`

Back up the PostgreSQL claim and the document storage claims together; a database backup alone is not a complete restore.

## Secrets

Two Vault-managed Secrets are used:

- `paperless-ngx-vault` supplies the Paperless application settings (`PAPERLESS_ALLOWED_HOSTS`, `PAPERLESS_CSRF_TRUSTED_ORIGINS`, `PAPERLESS_DBHOST`, `PAPERLESS_REDIS`, `PAPERLESS_SECRET_KEY`, `PAPERLESS_URL`).
- `postgres-paperless-ngx-vault` supplies the database credentials; `PAPERLESS_DBPASS` is mapped explicitly from its `POSTGRES_PASSWORD` key.

Keep `PAPERLESS_URL` and the CSRF/allowed-host settings aligned with the ingress hostname. The ingress uses subdomain `paperless-ngx` and certificate secret `paperless-ngx-tls`.
