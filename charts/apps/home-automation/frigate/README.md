# Frigate

Frigate runs as a host-networked NVR with Intel iGPU acceleration. The chart packages two split go2rtc inputs:

- `files/config.yaml` — main Frigate config, mounted as the ConfigMap template and copied to `/config/config.yaml` on each start.
- `files/go2rtc_homekit.yml` — HomeKit settings template, used only to seed `/config/go2rtc_homekit.yml` when that file is missing or empty.

## Runtime behavior

- `hostNetwork: true` is required for go2rtc WebRTC and HomeKit mDNS/HAP on the node network. The Deployment uses `Recreate` because a surge pod cannot bind the same host ports.
- `verify-media-disks` is a fail-closed init container. It verifies each configured media filesystem device and marker before Frigate can start, preventing an unmounted disk from being mistaken for the NVR storage.
- `seed-config` copies the main config template and resolves `{FRIGATE_NODE_IP}` from the Kubernetes downward API. The WebRTC candidate is `"{FRIGATE_NODE_IP}:8555"` plus `stun:8555`; no node IP is committed.
- The container reads `FRIGATE_*` credentials from the `frigate-vault` Secret, synced from `kv/home-automation/frigate`. Keys include the camera hosts/users/passwords, `FRIGATE_HOMEKIT_PIN`, and `FRIGATE_HOMEKIT_PAIRING`.
- Media, config, and GPU settings are deployment-specific; review `values.yaml` and `docs/operations/media-mount-identity.md` before changing mounts or storage.

## HomeKit configuration

HomeKit exports are dedicated go2rtc streams scaled on the iGPU to 1080p H.264 with Opus 16 kHz mono (`pinky_c125`, `pinky_c260_h264`); HAP only accepts H.264 at 1080p/720p/240p with Opus 16 kHz mono, and go2rtc passes streams through without resizing. Their keys in `files/go2rtc_homekit.yml` must stay identical to the go2rtc stream names, and the raw main streams feed Frigate recording (the `pinky_c125` stream name is the older HomeKit identity and is intentionally the scaled export).

HomeKit settings must live in `/config/go2rtc_homekit.yml`, not under `go2rtc.homekit` in Frigate's main config. Frigate regenerates the main generated go2rtc config on every start, so HomeKit pairings written there cannot persist. Do not move the `homekit:` section into `files/config.yaml`.

`seed-config` writes the HomeKit template only when `/config/go2rtc_homekit.yml` is absent or zero-length. This preserves pairings that go2rtc writes back after pairing. After initial seeding, change HomeKit settings through the go2rtc config editor (`http://<frigate-host>:1984/config.html`) or an explicit migration; do not blindly delete the file or overwrite it with an old template. The template contains only placeholders; actual PIN/pairings come from Vault and are never printed in logs.

If HomeKit cameras stop working:

1. Check `/config/go2rtc_homekit.yml` is non-empty and contains the expected cameras.
2. Check Frigate logs for `homekit`, `wrong PIN`, or `missing stream` errors.
3. Confirm the pod is using `hostNetwork` and the node network allows mDNS/HAP traffic.

## WebRTC

The same `seed-config` step resolves the node-IP candidate because go2rtc's generated config does not receive Frigate's environment substitution. If the candidate is wrong, check the Frigate pod's `status.hostIP` and `/config/config.yaml` after the init container completes.
