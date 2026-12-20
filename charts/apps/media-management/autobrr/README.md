# autobrr

## Authentication

autobrr uses its own built-in authentication; no SSO or Vault-managed application secret is required. `envSecret` is empty by default. `TZ` is defined in `defaultEnv` and rendered directly into the Deployment; set `envSecret` only if you add a Vault-managed Secret for additional environment variables.

Accounts are stored in autobrr's application database under `/srv/appdata/media-management/autobrr/config` and managed in the application under **Settings → Account**.

If the admin login is lost, use `autobrrctl` inside the pod:

```shell
kubectl -n media-management exec -it deploy/autobrr -- /usr/local/bin/autobrrctl create-user <username>
kubectl -n media-management exec -it deploy/autobrr -- /usr/local/bin/autobrrctl change-password <username>
```
