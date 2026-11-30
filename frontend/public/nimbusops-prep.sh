#!/usr/bin/env bash
# nimbusops-prep.sh - read-only target facts for NimbusOPS "Add Server".
# Run on the Ubuntu target: chmod +x nimbusops-prep.sh && ./nimbusops-prep.sh
# This script writes nothing, installs nothing, and starts or restarts no service.

set -u
export LC_ALL=C

valid_ipv4() {
  local ip="$1" o1 o2 o3 o4 octet
  printf '%s' "$ip" | grep -Eq '^[0-9]{1,3}(\.[0-9]{1,3}){3}$' || return 1
  IFS=. read -r o1 o2 o3 o4 <<EOF
$ip
EOF
  for octet in "$o1" "$o2" "$o3" "$o4"; do
    [ "$((10#$octet))" -le 255 ] || return 1
  done
  return 0
}

is_tailscale_ip() {
  local a b
  IFS=. read -r a b _ <<EOF
$1
EOF
  [ "$((10#$a))" -eq 100 ] && [ "$((10#$b))" -ge 64 ] && [ "$((10#$b))" -le 127 ]
}

is_private_ip() {
  local a b
  IFS=. read -r a b _ <<EOF
$1
EOF
  a=$((10#$a)); b=$((10#$b))
  [ "$a" -eq 10 ] && return 0
  [ "$a" -eq 172 ] && [ "$b" -ge 16 ] && [ "$b" -le 31 ] && return 0
  [ "$a" -eq 192 ] && [ "$b" -eq 168 ] && return 0
  [ "$a" -eq 127 ] && return 0
  [ "$a" -eq 169 ] && [ "$b" -eq 254 ] && return 0
  return 1
}

http_text() {
  local url="$1" header="${2:-}" timeout="${3:-2}" out=""
  if command -v curl >/dev/null 2>&1; then
    if [ -n "$header" ]; then
      out="$(curl -fsS --max-time "$timeout" -H "$header" "$url" 2>/dev/null || true)"
    else
      out="$(curl -fsS --max-time "$timeout" "$url" 2>/dev/null || true)"
    fi
  elif command -v wget >/dev/null 2>&1; then
    if [ -n "$header" ]; then
      out="$(wget -q -T "$timeout" --header="$header" -O - "$url" 2>/dev/null || true)"
    else
      out="$(wget -q -T "$timeout" -O - "$url" 2>/dev/null || true)"
    fi
  fi
  printf '%s' "$out" | tr -d '[:space:]'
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

# --- address detection: public first, controller route, then Tailscale ------
public_ip=""
public_source=""
imds_url='http://169.254.169.254/metadata/instance/network/interface/0/ipv4/ipAddress/0/publicIpAddress?api-version=2021-02-01&format=text'
candidate="$(http_text "$imds_url" 'Metadata: true' 1)"
if valid_ipv4 "$candidate" && ! is_private_ip "$candidate" && ! is_tailscale_ip "$candidate"; then
  public_ip="$candidate"
  public_source="Azure IMDS"
fi
if [ -z "$public_ip" ]; then
  for url in 'https://api.ipify.org' 'https://ifconfig.me/ip'; do
    candidate="$(http_text "$url" '' 2)"
    if valid_ipv4 "$candidate" && ! is_private_ip "$candidate" && ! is_tailscale_ip "$candidate"; then
      public_ip="$candidate"
      public_source="public lookup"
      break
    fi
  done
fi

route_ip=""
route_dev=""
if command -v ip >/dev/null 2>&1; then
  route_info="$(ip -4 -o route get 1.1.1.1 2>/dev/null || true)"
  route_ip="$(printf '%s\n' "$route_info" | sed -n 's/.* src \([0-9][0-9.]*\).*/\1/p' | head -n 1)"
  route_dev="$(printf '%s\n' "$route_info" | sed -n 's/.* dev \([a-zA-Z0-9_-]*\).*/\1/p' | head -n 1)"
fi
valid_ipv4 "$route_ip" || route_ip=""

addresses=""
interface=""
if command -v ip >/dev/null 2>&1; then
  while read -r addr dev; do
    [ -n "$addr" ] || continue
    [ "$dev" = "lo:" ] && continue
    case "$addresses" in *" $addr "*) continue ;; esac
    addresses="$addresses $addr"
    [ -z "$interface" ] && interface="${dev%:}"
  done <<EOF
$(ip -4 -o addr show scope global 2>/dev/null | awk '{sub(/\/.*/, "", $4); print $4, $2}')
EOF
fi
if [ -z "$addresses" ] && command -v hostname >/dev/null 2>&1; then
  addresses="$(hostname -I 2>/dev/null | tr ' ' '\n')"
fi

tailscale_addr=""; tailscale_if=""
private_addr=""; private_if=""
other_addr=""; other_if=""
for a in $addresses; do
  valid_ipv4 "$a" || continue
  case "$a" in
    127.*|169.254.*|0.0.0.0) continue ;;
  esac
  if is_tailscale_ip "$a"; then
    if [ -z "$tailscale_addr" ]; then tailscale_addr="$a"; tailscale_if="$interface"; fi
  elif is_private_ip "$a"; then
    if [ -z "$private_addr" ]; then private_addr="$a"; private_if="$interface"; fi
  else
    if [ -z "$other_addr" ]; then other_addr="$a"; other_if="$interface"; fi
  fi
done

ip_value="not detected"
ip_label=""
ip_reach_warning=""
if [ -n "$public_ip" ]; then
  ip_value="$public_ip"
  ip_label="Public IPv4 ($public_source)"
elif [ -n "$route_ip" ] && ! is_tailscale_ip "$route_ip"; then
  ip_value="$route_ip"
  ip_label="Private IPv4 (controller route)"
  interface="$route_dev"
elif [ -n "$private_addr" ]; then
  ip_value="$private_addr"
  ip_label="Private IPv4"
  interface="$private_if"
elif [ -n "$other_addr" ]; then
  ip_value="$other_addr"
  ip_label="Public IPv4 (local interface)"
  interface="$other_if"
elif [ -n "$tailscale_addr" ]; then
  ip_value="$tailscale_addr"
  ip_label="Tailscale IPv4"
  interface="$tailscale_if"
fi
if [ "$ip_value" != "not detected" ]; then
  [ -z "$public_ip" ] && [ -n "$interface" ] && ip_label="$ip_label on $interface"
  ip_value="$ip_value ($ip_label)"
  if [ -z "$public_ip" ]; then
    ip_reach_warning="WARNING: no public IPv4 detected. The controller needs an address reachable from the controller and pinned in its known_hosts; $ip_value may be rejected."
  fi
else
  ip_reach_warning="WARNING: no IPv4 detected. The controller needs a reachable address pinned in its known_hosts before Add server."
fi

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
ca_slug=""
if [ -n "$custom_ca" ]; then
  ca_value="$custom_ca"
  if command -v openssl >/dev/null 2>&1; then
    if openssl x509 -in "$custom_ca" -noout -text 2>/dev/null | grep -q 'CA:TRUE'; then
      ca_value="$ca_value (CA:TRUE verified)"
    else
      ca_value="$ca_value (CA:TRUE not verified)"
    fi
  fi
  ca_base="$(basename "$custom_ca")"
  case "$ca_base" in
    nimbusops-*-ca.pem)
      ca_stem="${ca_base%.pem}"
      ca_stem="${ca_stem#nimbusops-}"
      ca_stem="${ca_stem%-ca}"
      case "$ca_stem" in
        *-*) ca_slug="${ca_stem#*-}" ;;
        *) ca_slug="$ca_stem" ;;
      esac
      ca_slug="$(printf '%s' "$ca_slug" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9-]/-/g; s/^-*//; s/-*$//' | cut -c1-32)"
      ;;
  esac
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
if [ -n "$ca_slug" ]; then
  instance="$ca_slug"
  key_profile="$ca_slug"
else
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
fi
instance="${instance:0:32}"

if [ "$docker_status" = "installed, daemon reachable" ]; then
  mode="Telemetry-Only (default)"
else
  mode="Telemetry-Only (Docker unavailable)"
fi

# --- output: collect rows, then size the box to the longest value -----------
row_keys=()
row_values=()
row_sep=()
add_row() { row_keys+=("$1"); row_values+=("$2"); row_sep+=(0); }
add_sep() { row_keys+=(""); row_values+=(""); row_sep+=(1); }

add_sep
add_row 'NIMBUSOPS TARGET PREP' 'read-only facts for /servers/new'
add_row 'Detected OS' "$os_pretty ($os_id $os_version)"
add_row 'Architecture' "$arch / $kernel"
add_sep
add_row 'Hostname' "$hostname_value"
add_row 'IP address' "$ip_value"
add_row 'SSH port' "$ssh_port"
add_row 'SSH user' "$ssh_user"
add_row 'Key profile (suggested)' "$key_profile"
add_row 'Machine ID' "$machine_id"
add_row 'Instance name (suggested)' "$instance"
add_row 'CA bundle path' "$ca_value"
add_row 'Recommended mode' "$mode"
add_sep

key_width=26
value_width=43
for i in "${!row_values[@]}"; do
  [ "${row_sep[$i]}" -eq 1 ] && continue
  [ "${#row_keys[$i]}" -gt "$key_width" ] && key_width="${#row_keys[$i]}"
  [ "${#row_values[$i]}" -gt "$value_width" ] && value_width="${#row_values[$i]}"
done
inner_width=$((key_width + value_width + 3))

hr() { printf '+%*s+\n' "$inner_width" '' | tr ' ' '-'; }
row() { printf '| %-*s %-*s |\n' "$key_width" "$1" "$value_width" "$2"; }
for i in "${!row_keys[@]}"; do
  if [ "${row_sep[$i]}" -eq 1 ]; then
    hr
  else
    row "${row_keys[$i]}" "${row_values[$i]}"
  fi
done

if [ -n "$ip_reach_warning" ]; then
  printf '%s\n' "$ip_reach_warning"
fi
printf 'Docker runtime: %s; %s.\n' "$docker_status" "$docker_group"
if [ -n "$existing_units" ]; then
  printf 'Existing agent units: %s\n' "$existing_units"
fi
printf 'Copy the values above into Automatic Setup -> Add an Ubuntu server.\n'
printf 'Key profile must match an exact ID available in the UI dropdown; this box only suggests.\n'
printf 'Executor mode needs explicit operator authorization and Docker socket access.\n'
printf 'Read-only run: no files written, no packages installed, no service changed.\n'
