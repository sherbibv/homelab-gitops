# CrossWatch

CrossWatch synchronizes watchlists, history, ratings and playback progress across media servers and trackers. Connect Plex, Jellyfin and Trakt through its web UI and store provider credentials in the `/config` volume; do not add provider tokens or API keys to Git.

- Plex server URL: `http://plex.media-services.svc.cluster.local:32400`
- Jellyfin server URL: `http://jellyfin.media-services.svc.cluster.local:8096`
- Trakt uses the built-in PIN flow; no Trakt API app is required.
- UI authentication is mandatory; enable it on first setup.

Do not set a container memory limit: syncs need temporary RAM beyond the idle footprint. Back up `/srv/appdata/media-management/crosswatch/config` with the host backup routine.
