#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

if (( EUID != 0 )); then
  echo "Run $0 with sudo." >&2
  exit 1
fi

case "$#:${1:-}" in
  0:) output=shipping_archive ;;
  1:--supervisor) output=data ;;
  *) echo "Usage: $0 [--supervisor]" >&2; exit 2 ;;
esac

device=/dev/disk/by-label/BEAMdrive
mount_dir=/mnt/beamnode-usb

if [[ ! -b "$device" ]]; then
  echo "No USB volume labeled BEAMdrive is attached." >&2
  if [[ "$output" == shipping_archive ]]; then
    exit 0
  fi
  exit 1
fi

exec 9>/run/lock/beamnode-usb.lock
flock -w 20 9
if [[ -L "$mount_dir" ]]; then
  echo "Refusing a symlink for the USB mount point: $mount_dir" >&2
  exit 1
fi

fs=$(blkid -s TYPE -o value "$device")
case "$fs" in
  vfat|exfat) options="nodev,nosuid,noexec,uid=$(id -u pi),gid=$(id -g pi),umask=0027" ;;
  ext4) options=nodev,nosuid,noexec ;;
  *) echo "Unsupported BEAMdrive filesystem: $fs" >&2; exit 1 ;;
esac

if mountpoint -q "$mount_dir"; then
  mounted_device=$(findmnt -rn --mountpoint "$mount_dir" -o SOURCE)
  if [[ ! "$mounted_device" -ef "$device" ]]; then
    echo "A different device is already mounted at $mount_dir." >&2
    exit 1
  fi
else
  if findmnt -rn --source "$(readlink -f "$device")" >/dev/null; then
    echo "Unmount BEAMdrive from its other mount point before running this helper." >&2
    exit 1
  fi
  install -d -m 0755 -o root -g root "$mount_dir"
  mount -t "$fs" -o "$options" "$device" "$mount_dir"
fi

if [[ "$fs" == ext4 ]]; then
  # Open the directory without following links before changing its ownership.
  /usr/bin/python3 -I - "$mount_dir" "$output" <<'PY'
import os
import pwd
import stat
import sys

mount, name = sys.argv[1:]
pi = pwd.getpwnam("pi")
flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
parent = os.open(mount, flags)
try:
    try:
        os.mkdir(name, mode=0o750, dir_fd=parent)
    except FileExistsError:
        pass
    directory = os.open(name, flags, dir_fd=parent)
    try:
        os.fchown(directory, pi.pw_uid, pi.pw_gid)
        os.fchmod(directory, stat.S_IMODE(os.fstat(directory).st_mode) | stat.S_IRWXU)
    finally:
        os.close(directory)
finally:
    os.close(parent)
PY
else
  runuser -u pi -- mkdir -p "$mount_dir/$output"
fi

runuser -u pi -- test -w "$mount_dir/$output"
echo "BEAMdrive mounted at $mount_dir and $output is writable by pi."
