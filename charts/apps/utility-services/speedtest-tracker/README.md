# Speedtest Tracker

Requires the `speedtest-tracker-vault` Secret from Vault with `database-username`, `database-password`, `app-key`, and `app-url`. The deployment reads `app-url` directly as `APP_URL`, so the value must be present in the synced Secret. MariaDB and the application config both use persistent volumes; back them up and verify restoration before upgrades or storage changes.
