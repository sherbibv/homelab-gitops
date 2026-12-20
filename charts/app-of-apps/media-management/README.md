# Media Management

The media-management group contains one Application template per service in `templates/` and one chart per service under `charts/apps/media-management/`. The group `values.yaml` and templates define application registration, the shared repository/release source, and chart paths. Disable a service in the app-of-apps values rather than deleting its chart while its data or routes are still needed.
