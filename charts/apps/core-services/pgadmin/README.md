# pgAdmin

The chart expects credentials in its Vault-managed `pgadmin-vault` Secret (`PGADMIN_DEFAULT_EMAIL` and `PGADMIN_DEFAULT_PASSWORD`). Verify the Secret sync before starting the workload; do not create a competing Secret or store credentials in Git. Authentication is pgAdmin's own login, not SSO.
