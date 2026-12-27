# Posterizarr

Posterizarr renders poster, season and background artwork with Dynamic Overlays (IMDb, Rotten Tomatoes, TMDb, HDR, Dolby Vision, resolution badges) and uploads it to Plex, Jellyfin or Emby.

- Media server URL for Plex: `http://plex.media-services.svc.cluster.local:32400`
- Media server URL for Jellyfin: `http://jellyfin.media-services.svc.cluster.local:8096`
- Provider keys (TMDb, TheTVDB, Fanart.tv) and the media-server token are entered in the Web UI and stored on the `/config` PVC; this chart therefore wires no Vault secret.
- `RUN_TIME` is `disabled`; create schedules in the Web UI Scheduler so the container timer does not compete with it.
- Do not set a container memory limit: image processing bursts beyond the idle footprint.
- Persistent data lives under `/srv/appdata/media-management/posterizarr` (`config`, `assets`, `assetsbackup`, `manualassets`), owned by `1000:1000`. Back it up with the host backup routine.
