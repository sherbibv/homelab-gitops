# Media mount identity

Media workloads must prove the expected disk is mounted before the app starts. Without that check, an unmounted host path can look like an empty directory and cause writes to the OS disk.

## Setup

Each media disk root has a `.media-disk-identity` marker naming the disk identity. Provision markers with `bootstrap/media-disk-identity.sh` only with explicit approval. Then verify the mount with `findmnt -T <path>` and read the marker.

Media charts mount disk roots read-only and run an unprivileged `verify-media-disks` init container. It checks that each path is mounted separately from appdata and that the marker matches the configured identity.

## Recovery

If the guard fails, restore the expected mount and let the pod retry. Do not remove the guard or create a fake marker to force startup. If a disk disappears after startup, the guard cannot stop an active writer; use host and storage alerts instead.
