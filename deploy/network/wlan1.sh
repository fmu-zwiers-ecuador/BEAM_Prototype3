#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  exec sudo bash "$0" "$@"
fi

if ! ip link show dev wlan1 >/dev/null 2>&1; then
  echo "wlan1 is absent. Attach the supervisor uplink adapter and rerun setup." >&2
  exit 0
fi

network_dir=$(dirname "${BASH_SOURCE[0]}")
profile=/etc/wpa_supplicant/wpa_supplicant-wlan1.conf
template="$network_dir/wpa_supplicant-wlan1.conf"
wifi_unit=wpa_supplicant@wlan1.service
uplink_unit=beam-supervisor-uplink.service
unit_file="$network_dir/../systemd/$uplink_unit"

for dependency in wpa_cli dhcpcd; do
  if ! command -v "$dependency" >/dev/null; then
    echo "Missing $dependency. Restore package access and rerun supervisor setup with packages enabled." >&2
    exit 1
  fi
done

if [[ -L "$profile" || ( -e "$profile" && ! -f "$profile" ) ]]; then
  echo "Expected a regular file at $profile." >&2
  exit 1
fi

if [[ ! -s "$profile" ]] || grep -Eq \
    -e '^[[:space:]]*(identity="firstname\.lastname"|password="password")[[:space:]]*$' \
    -e '^[[:space:]]*(ca_cert="/path/to/fmu-ca\.pem"|domain_suffix_match="fmu-radius\.example")[[:space:]]*$' \
    "$profile"; then
  if ! tty -s; then
    echo "Run supervisor setup from a console or provision $profile before running unattended." >&2
    exit 1
  fi

  install -d -m 0755 "${profile%/*}"
  staged=$(mktemp "${profile%/*}/.beam-wlan1.XXXXXX")
  trap 'rm -f "$staged"' EXIT
  /usr/bin/python3 -I - "$template" "$staged" <<'PY'
import getpass
import sys
from pathlib import Path

with open("/dev/tty", encoding="utf-8") as console:
    def prompt(label):
        print(label, end="", file=sys.stderr, flush=True)
        return console.readline().strip()

    identity = prompt("FMU Patriot Portal username: ")
    cert = Path(prompt("Path to the FMU Wi-Fi CA certificate (PEM): "))
    server = prompt("FMU authentication server name: ")
    if not identity or not server or not cert.is_absolute() or not cert.is_file():
        raise SystemExit("Enter your username, the full path to the FMU CA certificate, and the server name.")

    password = getpass.getpass("FMU Patriot Portal password: ")
    if not password:
        raise SystemExit("The password is required to create the FMU profile.")

template, staged = map(Path, sys.argv[1:])
text = template.read_text(encoding="utf-8")
# wpa_supplicant accepts strings as hex bytes, including quotes and backslashes.
for placeholder, value in (
    ('"firstname.lastname"', identity),
    ('"password"', password),
    ('"/path/to/fmu-ca.pem"', str(cert)),
    ('"fmu-radius.example"', server),
):
    if placeholder not in text:
        raise SystemExit("The FMU Wi-Fi profile template is incomplete.")
    text = text.replace(placeholder, value.encode("utf-8").hex(), 1)
staged.write_text(text, encoding="utf-8")
PY
  mv -fT "$staged" "$profile"
  echo "Saved the FMU Wi-Fi profile at $profile."
fi
chown root:root "$profile"
chmod 0600 "$profile"

systemd-analyze verify "$unit_file"
install -m 0644 "$unit_file" "/etc/systemd/system/$uplink_unit"
systemctl daemon-reload

if systemctl is-active --quiet NetworkManager.service; then
  nmcli device set wlan1 managed no
fi

radio=$(iw dev wlan1 info | awk '$1 == "wiphy" {print "phy" $2}')
radio_id=$(rfkill --noheadings --output ID,DEVICE | awk -v radio="$radio" '$2 == radio {print $1; exit}')
if [[ -n "$radio_id" ]]; then
  rfkill unblock "$radio_id"
fi
ip link set dev wlan1 up

if ! systemctl is-active --quiet "$uplink_unit"; then
  # Replace a DHCP client from the old manual setup on this interface only.
  dhcpcd --exit wlan1 >/dev/null 2>&1 || true
fi
if ! systemctl is-active --quiet "$wifi_unit" && wpa_cli -i wlan1 ping 2>/dev/null | grep -qx PONG; then
  # The previous bench instructions started this exact standalone command.
  if ! pkill -fx '(/usr/sbin/|/sbin/)?wpa_supplicant -B -i wlan1 -c /etc/wpa_supplicant/wpa_supplicant-wlan1\.conf'; then
    echo "Another supplicant manages wlan1. Release wlan1 from it and rerun setup." >&2
    exit 1
  fi
  for ((attempt = 0; attempt < 5; attempt++)); do
    if ! wpa_cli -i wlan1 ping 2>/dev/null | grep -qx PONG; then
      break
    fi
    sleep 1
  done
fi

systemctl enable "$uplink_unit"
systemctl restart "$wifi_unit" "$uplink_unit"
echo "Waiting for wlan1 to authenticate and get an IPv4 route..."
for ((attempt = 0; attempt < 45; attempt++)); do
  status=$(wpa_cli -i wlan1 status 2>/dev/null || true)
  if grep -qx 'wpa_state=COMPLETED' <<< "$status" && [[ -n "$(ip -4 route show default dev wlan1)" ]]; then
    ip -br -4 addr show dev wlan1
    ip -4 route show default dev wlan1
    exit 0
  fi
  sleep 1
done

if grep -qx 'wpa_state=COMPLETED' <<< "$status"; then
  echo "wlan1 authenticated, but DHCP did not supply an IPv4 default route." >&2
else
  echo "wlan1 did not authenticate within 45 seconds." >&2
  grep '^wpa_state=' <<< "$status" >&2 || true
fi
echo "Check: sudo journalctl -b -u $wifi_unit -u $uplink_unit" >&2
exit 1
