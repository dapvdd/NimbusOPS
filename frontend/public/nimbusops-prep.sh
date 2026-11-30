#!/usr/bin/env bash
# nimbusops-prep.sh - read-only target facts for NimbusOPS "Add Server".
# Run on the Ubuntu target: chmod +x nimbusops-prep.sh && ./nimbusops-prep.sh
# This script writes nothing, installs nothing, and starts or restarts no service.

set -u
export LC_ALL=C

WIDTH=74
hr() { printf '+%s+\n' "$(printf '%*s' "$WIDTH" '' | tr ' ' '-')"; }
kv() {
  local key="$1" value="$2"
  value="${value:0:43}"
  printf '| %-26s %-43s |\n' "$key" "$value"
}

# --- operating system -------------------------------------------------------
os_pretty="unknown"
os_id=""
os_version=""
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  os_pretty="${PRETTY_NAME:-unknown}"
  os_id="${ID:-}"
  os_version="${VERSION_ID:-}"
fi
arch="$(uname -m 2>/dev/null || printf unknown)"
kernel="$(uname -sr 2>/dev/null || printf unknown)"

# --- hostname ---------------------------------------------------------------
hostname_value="$(hostname 2>/dev/null || cat /proc/sys/kernel/hostname 2>/dev/null || printf unknown)"

# --- active non-loopback IPv4 -----------------------------------------------
addresses=""
interface=""
if command -v ip >/dev/null 2>&1; then
  while read -r addr dev; do
    [ -n "$addr" ] || continue
    [ "$dev" = "lo" ] && continue
    case "$addresses" in *" $addr "*) continue ;; esac
    addresses="$addresses $addr"
    [ -z "$interface" ] && interface="$dev"
  done <<EOF
$(ip -4 -o addr show scope global 2>/dev/null | awk '{sub(/\/.*/, "", $4); gsub(/:$/, "", $2); print $4, $2}')
EOF
fi
if [ -z "$addresses" ] && command -v hostname >/dev/null 2>&1; then
  addresses="$(hostname -I 2>/dev/null | tr ' ' '\n')"
fi

vbox_addr=""
tailscale_addr=""
other_addr=""
for a in $addresses; do
  case "$a" in
    127.*|169.254.*|0.0.0.0) continue ;;
  esac
  case "$a" in
    192.168.56.*) [ -n "$vbox_addr" ] || vbox_addr="$a" ;;
    100.*) [ -n "$tailscale_addr" ] || tailscale_addr="$a" ;;
    *) [ -n "$other_addr" ] || other_addr="$a" ;;
  esac
done
ip_value="${vbox_addr:-${tailscale_addr:-${other_addr:-not detected}}}"
ip_note=""
if [ "$ip_value" != "not detected" ]; then
  case "$ip_value" in
    192.168.56.*) ip_note="VirtualBox host-only" ;;
    100.*) ip_note="Tailscale" ;;
    *) ip_note="global interface" ;;
  esac
  [ -n "$interface" ] && ip_note="$ip_note on $interface"
  if [ -n "$vbox_addr" ] && [ -n "$tailscale_addr" ] && [ "$ip_value" = "$vbox_addr" ]; then
    ip_note="$ip_note; Tailscale $tailscale_addr also present"
  fi
fi
[ -n "$ip_note" ] && ip_value="$ip_value ($ip_note)"

# --- listening SSH port -----------------------------------------------------
ssh_port=""
if command -v ss >/dev/null 2>&1; then
  ssh_port="$(ss -H -ltnp 2>/dev/null | grep -i sshd | awk '{print $4}' | sed -n 's/.*:\([0-9][0-9]*\)$/\1/p' | head -n 1)"
  if [ -z "$ssh_port" ]; then
    ssh_port="$(ss -H -ltn 2>/dev/null | awk '{print $4}' | grep -E ':22$' | head -n 1 | sed -n 's/.*:\([0-9][0-9]*\)$/\1/p')"
  fi
fi
if [ -z "$ssh_port" ] && command -v netstat >/dev/null 2>&1; then
  ssh_port="$(netstat -ltnp 2>/dev/null | grep -i sshd | awk '{print $4}' | sed -n 's/.*:\([0-9][0-9]*\)$/\1/p' | head -n 1)"
fi
if [ -z "$ssh_port" ] && [ -r /etc/ssh/sshd_config ]; then
  ssh_port="$(sed -n 's/^[[:space:]]*Port[[:space:]]\+\([0-9][0-9]*\).*/\1/p' /etc/ssh/sshd_config | head -n 1)"
  [ -n "$ssh_port" ] && ssh_port="$ssh_port (configured, verify listening)"
fi
[ -z "$ssh_port" ] && ssh_port="22 (default, verify)"

# --- SSH user ---------------------------------------------------------------
ssh_user="${SUDO_USER:-${USER:-$(id -un 2>/dev/null || printf unknown)}}"

# --- machine ID -------------------------------------------------------------
machine_id=""
if [ -r /etc/machine-id ]; then
  machine_id="$(tr -d '\n[:space:]' < /etc/machine-id 2>/dev/null || true)"
fi
if [ -z "$machine_id" ] && [ -r /var/lib/dbus/machine-id ]; then
  machine_id="$(tr -d '\n[:space:]' < /var/lib/dbus/machine-id 2>/dev/null || true)"
fi
if ! printf '%s' "$machine_id" | grep -Eq '^[0-9a-fA-F]{32}$'; then
  machine_id="unavailable (expected 32 hex)"
fi

# --- local CA bundle status -------------------------------------------------
system_ca="/etc/ssl/certs/ca-certificates.crt"
custom_ca=""
for candidate in /etc/nimbusops-az01-ca.pem /etc/nimbusops-ca.pem /etc/nimbusops-*-ca.pem /usr/local/share/ca-certificates/*.crt; do
  [ -f "$candidate" ] || continue
  custom_ca="$candidate"
  break
done
if [ -n "$custom_ca" ]; then
  ca_value="$custom_ca"
  if command -v openssl >/dev/null 2>&1; then
    if openssl x509 -in "$custom_ca" -noout -text 2>/dev/null | grep -q 'CA:TRUE'; then
      ca_value="$ca_value (CA:TRUE verified)"
    else
      ca_value="$ca_value (CA:TRUE not verified)"
    fi
  fi
else
  ca_value="(leave blank)"
  if [ -r "$system_ca" ]; then
    ca_value="$ca_value - system bundle present"
  else
    ca_value="$ca_value - system bundle missing"
  fi
fi

# --- Docker runtime ---------------------------------------------------------
docker_status="not installed"
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    docker_status="installed, daemon reachable"
  else
    docker_status="installed, daemon unreachable"
  fi
fi
if getent group docker >/dev/null 2>&1; then
  docker_group="docker group present"
else
  docker_group="docker group absent"
fi

# --- existing NimbusOps agents ----------------------------------------------
existing_units=""
if command -v systemctl >/dev/null 2>&1; then
  existing_units="$(systemctl list-units --all --plain --no-legend 'nimbusops-agent*' 2>/dev/null | awk '{print $1}' | tr '\n' ' ')"
fi

# --- suggestions ------------------------------------------------------------
first_key=""
for candidate in "${HOME:-/root}"/.ssh/*.pub; do
  [ -f "$candidate" ] || continue
  first_key="$(basename "$candidate" .pub)"
  break
done
if [ -n "$first_key" ]; then
  key_profile="${ssh_user}/${first_key}"
else
  key_profile="${ssh_user} (no local .pub found)"
fi

slug="$(printf '%s' "$hostname_value" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9-]/-/g; s/^-*//; s/-*$//' | cut -c1-24)"
[ -n "$slug" ] || slug="nimbusops-target"
case "$slug" in
  [a-z0-9]*) ;;
  *) slug="nimbusops-$slug" ;;
esac
instance="$slug"
[ -n "$existing_units" ] && instance="${slug}-02"
instance="${instance:0:32}"

if [ "$docker_status" = "installed, daemon reachable" ]; then
  mode="Telemetry-Only (default)"
else
  mode="Telemetry-Only (Docker unavailable)"
fi

# --- output -----------------------------------------------------------------
hr
kv 'NIMBUSOPS TARGET PREP' 'read-only facts for /servers/new'
hr
kv 'Detected OS' "$os_pretty ($os_id $os_version)"
kv 'Architecture' "$arch / $kernel"
hr
kv 'Hostname' "$hostname_value"
kv 'IP address' "$ip_value"
kv 'SSH port' "$ssh_port"
kv 'SSH user' "$ssh_user"
kv 'Key profile (suggested)' "$key_profile"
kv 'Machine ID' "$machine_id"
kv 'Instance name (suggested)' "$instance"
kv 'CA bundle path' "$ca_value"
kv 'Recommended mode' "$mode"
hr
printf 'Docker runtime: %s; %s.\n' "$docker_status" "$docker_group"
if [ -n "$existing_units" ]; then
  printf 'Existing agent units: %s\n' "$existing_units"
fi
printf 'Copy the values above into Automatic Setup -> Add an Ubuntu server.\n'
printf 'Key profile must be an exact ID configured by the operator; this box only suggests.\n'
printf 'Executor mode needs explicit operator authorization and Docker socket access.\n'
printf 'Read-only run: no files written, no packages installed, no service changed.\n'
