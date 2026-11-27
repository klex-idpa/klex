#!/usr/bin/env bash
# Makes the Pi open its own WLAN for the dashboard laptop (F02): fixed
# address, DHCP for the laptop, no internet needed. Uses NetworkManager, the
# network service of current Raspberry Pi OS.
#
#     ./deploy/wlan-ap.sh                 asks for the WLAN password
#     KLEX_WLAN_PASSWORD=... ./deploy/wlan-ap.sh
#
# Settings through the environment, with defaults:
#     KLEX_WLAN_SSID=kleX   KLEX_WLAN_ADDRESS=10.42.0.1/24
#     KLEX_WLAN_COUNTRY=CH  KLEX_WLAN_CHANNEL=6  KLEX_WLAN_IF=wlan0
#
# Safe to run again: an existing profile "klex-ap" is replaced.
#
# WARNING: wlan0 leaves the network it is in now. Run this at the Pi itself
# or over a network cable, not over an SSH session through the same WLAN.
# Back to a normal WLAN: sudo nmcli connection delete klex-ap

set -euo pipefail

SSID="${KLEX_WLAN_SSID:-kleX}"
ADDRESS="${KLEX_WLAN_ADDRESS:-10.42.0.1/24}"
COUNTRY="${KLEX_WLAN_COUNTRY:-CH}"
CHANNEL="${KLEX_WLAN_CHANNEL:-6}"
IFACE="${KLEX_WLAN_IF:-wlan0}"
PROFILE="klex-ap"
PASSWORD="${KLEX_WLAN_PASSWORD:-}"

if ! command -v nmcli >/dev/null; then
    echo "nmcli fehlt: Dieses Skript braucht NetworkManager." >&2
    exit 1
fi
if [ -z "$PASSWORD" ]; then
    read -r -s -p "WLAN-Passwort für \"$SSID\" (mindestens 8 Zeichen): " PASSWORD
    echo
fi
if [ "${#PASSWORD}" -lt 8 ] || [ "${#PASSWORD}" -gt 63 ]; then
    echo "Das Passwort muss 8 bis 63 Zeichen lang sein (WPA2)." >&2
    exit 1
fi

# Without a country the radio stays blocked.
sudo raspi-config nonint do_wifi_country "$COUNTRY"
sudo nmcli radio wifi on

if sudo nmcli -t -f NAME connection show | grep -qx "$PROFILE"; then
    sudo nmcli connection delete "$PROFILE"
fi

# ipv4.method shared: NetworkManager takes the fixed address and hands out
# addresses to the laptop. There is no uplink, so no internet.
sudo nmcli connection add type wifi ifname "$IFACE" con-name "$PROFILE" ssid "$SSID" \
    autoconnect yes connection.autoconnect-priority 100 \
    802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel "$CHANNEL" \
    wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.psk "$PASSWORD" \
    ipv4.method shared ipv4.addresses "$ADDRESS" ipv6.method disabled

sudo nmcli connection up "$PROFILE"

cat <<TEXT

WLAN "$SSID" läuft und startet bei jedem Einschalten von selbst.
Adresse des Geräts: ${ADDRESS%/*}
Am Laptop: mit "$SSID" verbinden, dann das Dashboard im Browser öffnen
(Adresse und Port: docs/installation.md).
TEXT
