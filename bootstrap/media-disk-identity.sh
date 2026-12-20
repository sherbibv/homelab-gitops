#!/bin/sh
# Provision the identity marker the media guard reads.
#
#   media-disk-identity.sh /mnt/media-1 media-1
#
# Run this on the node, once per data disk, before the guard ships to that workload.
# The guard only reads the marker: a marker written by the workload it guards would
# prove nothing, and one written blindly onto an unmounted mountpoint would certify
# the OS disk. So this refuses unless the mountpoint is the mount itself.
set -eu
mountpoint=${1:?usage: media-disk-identity.sh <mountpoint> <identity>}
identity=${2:?usage: media-disk-identity.sh <mountpoint> <identity>}

[ -d "$mountpoint" ] || { echo "refusing: $mountpoint is not a directory" >&2; exit 1; }
target=$(findmnt -T "$mountpoint" -no TARGET)
source=$(findmnt -T "$mountpoint" -no SOURCE)
fstype=$(findmnt -T "$mountpoint" -no FSTYPE)
[ "$target" = "$mountpoint" ] || { echo "refusing: $mountpoint resolves to the filesystem mounted at $target" >&2; exit 1; }
[ "$target" != "/" ] || { echo "refusing: $mountpoint is the root filesystem" >&2; exit 1; }
[ "$fstype" != "overlay" ] && [ "$fstype" != "tmpfs" ] || { echo "refusing: $mountpoint is $fstype, not a data disk" >&2; exit 1; }

marker="$mountpoint/.media-disk-identity"
if [ -e "$marker" ]; then
  current=$(tr -d '[:space:]' < "$marker")
  if [ "$current" = "$identity" ]; then
    echo "already provisioned: $marker = $identity ($source, $fstype)"
    exit 0
  fi
  echo "refusing: $marker already names $current; a renamed or replaced disk needs a deliberate decision" >&2
  exit 1
fi

printf '%s\n' "$identity" > "$marker.tmp"
mv "$marker.tmp" "$marker"
sync
echo "provisioned: $marker = $identity ($source, $fstype)"
echo "verify: findmnt -T $mountpoint -no TARGET,SOURCE,FSTYPE && cat $marker"
