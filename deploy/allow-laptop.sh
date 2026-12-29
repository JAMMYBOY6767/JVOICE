#!/usr/bin/env bash
# Run ON THE SERVER, once: lets Jarvis on your PC look at what's wrong here, restart Jarvis
# here, and keep its encrypted backups here (~/jarvis-backups, the newest 30). Nothing else.
# Settings > Server alerts on the PC gives you the whole command, with the PC's key in it.
#
# The key can't open a shell: sshd runs ~/.local/bin/jarvis-check whatever is asked for, and only from Tailscale.
# To undo it, delete the line ending "jarvis-pc" from ~/.ssh/authorized_keys.
set -euo pipefail

key="${1:-} ${2:-}"
if ! [[ "$key" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]{60,80}$ ]]; then
  echo "That isn't the key from Jarvis's settings. Copy the whole command again." >&2
  exit 1
fi
[ "$(id -u)" != 0 ] || { echo "Run this as your normal user, not root." >&2; exit 1; }

mkdir -p ~/.local/bin ~/.ssh
chmod 700 ~/.ssh
cat > ~/.local/bin/jarvis-check <<'CHECK'
#!/usr/bin/env bash
# Made by deploy/allow-laptop.sh. The only thing the PC's key can run. Prints facts, one "name=value" a line.
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin LC_ALL=C
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
listening() { ss -ltnH 'sport = :8767' 2>/dev/null | grep -q . && echo yes || echo no; }

case "${SSH_ORIGINAL_COMMAND:-}" in
check)
  echo "uptime_s=$(cut -d. -f1 /proc/uptime)"
  echo "disk_pct=$(df -P "$HOME" | awk 'NR==2 {sub("%","",$5); print $5}')"
  echo "mem_free_pct=$(awk '/^MemTotal/ {t=$2} /^MemAvailable/ {a=$2} END {if (t) print int(100*a/t)}' /proc/meminfo)"
  hot=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
  [ -n "$hot" ] && echo "temp_c=$((hot / 1000))"
  systemctl --user show jarvis -p LoadState -p ActiveState -p SubState -p Result -p NRestarts -p ExecMainStatus 2>/dev/null
  echo "listening=$(listening)"
  tailscale serve status 2>/dev/null | grep -q 8767 && echo "serve=yes" || echo "serve=no"
  journalctl --user -u jarvis -n 40 -o cat --no-pager 2>/dev/null | grep -v '^[[:space:]]*$' | tail -12 | cut -c1-300 | sed 's/^/log=/'
  ;;
restart)
  systemctl --user reset-failed jarvis 2>/dev/null
  systemctl --user restart jarvis || { echo "restarted=no"; exit 0; }
  for _ in $(seq 45); do
    [ "$(listening)" = yes ] && { echo "restarted=yes"; exit 0; }
    sleep 1
  done
  echo "restarted=no"
  ;;
backup)
  umask 077
  dir=~/jarvis-backups
  mkdir -p "$dir" && cd "$dir" || exit 1
  head -c 52428801 > .new
  size=$(stat -c %s .new)
  if [ "$size" -lt 32 ] || [ "$size" -gt 52428800 ]; then rm -f .new; echo "saved=no"; exit 1; fi
  name="jarvis-$(date +%Y%m%d-%H%M%S).enc"
  mv .new "$name" && ln -sfn "$name" latest.enc
  ls -1 jarvis-*.enc | sort -r | tail -n +31 | xargs -r rm -f --
  echo "saved=yes"
  echo "sha256=$(sha256sum "$name" | cut -d' ' -f1)"
  ;;
latest)
  cat ~/jarvis-backups/latest.enc
  ;;
*)
  echo "refused"
  exit 1
  ;;
esac
CHECK
chmod 700 ~/.local/bin/jarvis-check

touch ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
others=$(grep -v ' jarvis-pc$' ~/.ssh/authorized_keys || true)   # a new key replaces the old one; yours stay
{
  [ -z "$others" ] || printf '%s\n' "$others"
  printf 'restrict,from="100.64.0.0/10,fd7a:115c:a1e0::/48",command="%s/.local/bin/jarvis-check" %s jarvis-pc\n' "$HOME" "$key"
} > ~/.ssh/authorized_keys.new
chmod 600 ~/.ssh/authorized_keys.new
mv ~/.ssh/authorized_keys.new ~/.ssh/authorized_keys

echo
echo "Done. In Jarvis's settings on your PC, type this as the login name:  $(id -un)"
