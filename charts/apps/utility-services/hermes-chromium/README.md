# Hermes Chromium

Optional browser workload, stopped by default (`replicas: 0`). The chart uses the `hermes-chromium-vault` Secret (`CHROMIUM_REMOTE_DEBUGGING`, `SECURE_CONNECTION`, `WEB_AUTHENTICATION_PASSWORD`) and the `hermes-chromium-config` claim. Verify the Secret and claim exist before increasing the replica count. See `values.yaml` for the chart values.
