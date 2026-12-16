#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
umask 077

case "${1:-}" in
  node|supervisor) role=$1 ;;
  *) echo "Usage: sudo $0 node|supervisor" >&2; exit 2 ;;
esac
if (( EUID != 0 )); then
  echo "Run $0 with sudo." >&2
  exit 1
fi

exec 9>/run/lock/beamnode-cron.lock
flock -x 9
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
backup_dir=/var/backups/beamnode-cron

remove_beam_jobs() {
  awk -v role="$role" -v system_table="${2:-0}" '
    BEGIN {
      old = "/home/pi/BEAMNode_Prototype2/"
      current = "/home/pi/BEAM_Prototype3/"
      if (role == "node") {
        jobs[old "scripts/node/scheduler.py"]
        jobs[old "scripts/node/launcher.py"]
        jobs[old "scripts/node/sensor_detection/detect.py"]
        jobs[old "scripts/node/shipping_queuing/shipping.py"]
        jobs[old "scripts/node/move_to_drive.sh"]
        jobs[old "scripts/node/shipping_queuing/move_shipping_to_beamdrive.sh"]
        jobs[current "src/beamnode/scheduling/scheduler.py"]
        jobs[current "src/beamnode/cli/launcher.py"]
        jobs[current "src/beamnode/cli/detect.py"]
        jobs[current "src/beamnode/storage/shipping.py"]
        jobs[current "src/beamnode/storage/move_shipping_to_beamdrive.sh"]
      } else {
        jobs[old "supervisor/data_collection/retryqueue.py"]
        jobs[old "supervisor/data_collection/ping_nodes_10min.py"]
        jobs[old "supervisor/data_collection/retrylogic.sh"]
        jobs[old "scripts/node/shipping_queuing/retryqueue.py"]
        jobs[old "scripts/node/shipping_queuing/ping_nodes_10min.py"]
        jobs[old "scripts/node/shipping_queuing/retrylogic.sh"]
        jobs[current "src/beamnode/supervisor/retryqueue.py"]
        jobs[current "src/beamnode/supervisor/ping_nodes_10min.py"]
        jobs[current "src/beamnode/supervisor/retrylogic.sh"]
      }
    }
    function invokes(command, path,   offset, before, after) {
      offset = index(command, path)
      if (!offset) return 0
      before = substr(command, 1, offset - 1)
      after = substr(command, offset + length(path), 1)
      if (after ~ /[[:alnum:]_.\/-]/) return 0
      if (before ~ /(^|[;\047\042])[[:space:]]*$/) return 1
      return before ~ /(^|[;\047\042])[[:space:]]*(\/[^[:space:]\047\042;]*\/)?(python(3([.][0-9]+)?)?|bash|sh)([[:space:]]+-[^[:space:]\047\042;]+)*[[:space:]]+[\047\042]?$/
    }
    /^[[:space:]]*#/ {
      if (role == "node" && $0 ~ /^# === BEAMNode cron \(managed\) (BEGIN|END) ===$/) next
      print
      next
    }
    !/^[[:space:]]*(@[[:alpha:]]+|[0-9*])/ { print; next }
    role == "node" && $1 == "@reboot" && index($0, "cron boot hook ran") && index($0, "/cron_install.log") { next }
    {
      command = $0
      sub(/^[[:space:]]+/, "", command)
      fields = ($1 ~ /^@/ ? 1 : 5) + system_table
      for (field = 0; field < fields; field++) sub(/^[^[:space:]]+[[:space:]]+/, "", command)
      for (path in jobs) if (invokes(command, path)) next
      print
    }
  ' "$1" > "$scratch/filtered"
}

save_backup() {
  local original=$1 label=$2 backup
  install -d -m 0700 "$backup_dir"
  backup=$(mktemp "$backup_dir/$role-$label.XXXXXX")
  cat "$original" > "$backup"
  echo "Saved the original cron configuration to $backup"
}

for user in pi root; do
  if ! crontab -u "$user" -l > "$scratch/crontab" 2> "$scratch/error"; then
    if grep -Fxq "no crontab for $user" "$scratch/error"; then
      continue
    fi
    cat "$scratch/error" >&2
    exit 1
  fi
  remove_beam_jobs "$scratch/crontab"
  if ! cmp -s "$scratch/crontab" "$scratch/filtered"; then
    save_backup "$scratch/crontab" "$user"
    crontab -u "$user" "$scratch/filtered"
  fi
done

for table in /etc/crontab /etc/cron.d/*; do
  [[ -f "$table" && ! -L "$table" ]] || continue
  remove_beam_jobs "$table" 1
  if ! cmp -s "$table" "$scratch/filtered"; then
    save_backup "$table" "system-${table##*/}"
    replacement=$(mktemp "${table%/*}/.beamnode-cron.XXXXXX")
    cp -p "$table" "$replacement"
    cat "$scratch/filtered" > "$replacement"
    mv -f "$replacement" "$table"
  fi
done
