#!/usr/bin/env bash
# Pasang atau perbarui HRM TelcoNusa di VPS Ubuntu (dijalankan dengan sudo, aman diulang).
#
#   sudo bash setup-vps.sh [branch]        default branch: main
#
# Sebelumnya /etc/hrm/hrm.env dan /etc/hrm/ngrok.yml harus sudah ada (dikirim dari laptop
# oleh deploy/vps.ps1 env). Yang dipasang:
#   - user sistem `hrm`, kode di /opt/hrm/repo (sparse checkout: hanya services/hrm-api)
#   - virtualenv /opt/hrm/venv
#   - ngrok di /usr/local/bin/ngrok
#   - systemd: hrm-api.service (127.0.0.1:8002) dan hrm-ngrok.service
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/mirzamhy/telconusa.git}"
BRANCH="${1:-${BRANCH:-main}}"
BASE=/opt/hrm
APP="$BASE/repo/services/hrm-api"

[ "$(id -u)" = 0 ] || { echo "Jalankan dengan sudo"; exit 1; }
for f in /etc/hrm/hrm.env /etc/hrm/ngrok.yml; do
  [ -f "$f" ] || { echo "$f belum ada. Kirim dulu dari laptop: deploy/vps.ps1 env"; exit 1; }
done

echo "== paket sistem"
need=()
command -v git >/dev/null || need+=(git)
python3 -c 'import venv, ensurepip' 2>/dev/null || need+=(python3-venv)
if [ ${#need[@]} -gt 0 ]; then apt-get update -qq && apt-get install -y -qq "${need[@]}"; fi

echo "== user hrm"
id hrm >/dev/null 2>&1 || useradd --system --home-dir "$BASE" --create-home --shell /usr/sbin/nologin hrm
chown root:hrm /etc/hrm /etc/hrm/hrm.env /etc/hrm/ngrok.yml
chmod 750 /etc/hrm
chmod 640 /etc/hrm/hrm.env /etc/hrm/ngrok.yml

echo "== kode (branch $BRANCH)"
if [ ! -d "$BASE/repo/.git" ]; then
  sudo -u hrm git clone --quiet --filter=blob:none --no-checkout "$REPO_URL" "$BASE/repo"
  sudo -u hrm git -C "$BASE/repo" sparse-checkout set services/hrm-api
fi
sudo -u hrm git -C "$BASE/repo" fetch --quiet origin "$BRANCH"
sudo -u hrm git -C "$BASE/repo" checkout --quiet -B "$BRANCH" "origin/$BRANCH"
sudo -u hrm git -C "$BASE/repo" log -1 --format='   commit %h %s'

echo "== virtualenv"
[ -x "$BASE/venv/bin/python" ] || sudo -u hrm python3 -m venv "$BASE/venv"
stamp="$BASE/venv/.requirements.sha256"
now=$(sha256sum "$APP/requirements.txt" | cut -d' ' -f1)
if [ "$(cat "$stamp" 2>/dev/null)" != "$now" ]; then
  sudo -u hrm "$BASE/venv/bin/pip" install --quiet --upgrade pip
  sudo -u hrm "$BASE/venv/bin/pip" install --quiet -r "$APP/requirements.txt"
  echo "$now" | sudo -u hrm tee "$stamp" >/dev/null
else
  echo "   paket sudah sesuai requirements.txt"
fi

echo "== ngrok"
if ! command -v ngrok >/dev/null; then
  arch=$(dpkg --print-architecture)   # amd64 / arm64
  tmp=$(mktemp -d)
  curl -fsSL "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-${arch}.tgz" -o "$tmp/ngrok.tgz"
  tar -xzf "$tmp/ngrok.tgz" -C /usr/local/bin ngrok
  rm -rf "$tmp"
fi
ngrok version

echo "== systemd"
install -m 644 "$APP/deploy/hrm-api.service" /etc/systemd/system/hrm-api.service
install -m 644 "$APP/deploy/hrm-ngrok.service" /etc/systemd/system/hrm-ngrok.service
systemctl daemon-reload
systemctl enable --quiet hrm-api hrm-ngrok
systemctl restart hrm-api
systemctl restart hrm-ngrok

echo "== cek"
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8002/api/v1/health >/dev/null 2>&1; then echo "   API OK"; break; fi
  sleep 2
  [ "$i" = 30 ] && { echo "   API belum menjawab: journalctl -u hrm-api -n 80"; exit 1; }
done
for i in $(seq 1 15); do
  url=$(curl -fsS http://127.0.0.1:4040/api/tunnels 2>/dev/null | python3 -c 'import sys,json; t=[x["public_url"] for x in json.load(sys.stdin)["tunnels"] if x["public_url"].startswith("https")]; print(t[0] if t else "")' 2>/dev/null || true)
  if [ -n "$url" ]; then echo "   Publik: $url"; break; fi
  sleep 2
  [ "$i" = 15 ] && echo "   Tunnel belum aktif: journalctl -u hrm-ngrok -n 50"
done
echo "Selesai."
