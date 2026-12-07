#!/usr/bin/env bash
# Install or update Restaurant Index on Unraid (or any Linux host with Docker).
#   Public repo:   curl -fsSL https://raw.githubusercontent.com/bennybanano/restaurant-index/main/scripts/install.sh | bash
#   Private repo:  read -rsp "GitHub token: " GH_TOKEN; echo; export GH_TOKEN
#                  curl -fsSL -H "Authorization: Bearer $GH_TOKEN" https://raw.githubusercontent.com/bennybanano/restaurant-index/main/scripts/install.sh | bash
# The token (read-only, this repo only) is remembered in /mnt/user/appdata/.restaurant-index-token
# so later updates need only the first line plus that header. Code goes to
# /mnt/user/appdata/restaurant-index-src, data to /mnt/user/appdata/restaurant-index.
# Running it again updates the code and restarts the container; data and settings are kept.
set -euo pipefail

OWNER_REPO="${RI_REPO:-bennybanano/restaurant-index}"
BRANCH="${RI_BRANCH:-main}"
BASE="${RI_BASE:-/mnt/user/appdata}"
SRC="$BASE/restaurant-index-src"
DATA="$BASE/restaurant-index"
NAME="restaurant-index"
IMAGE="restaurant-index:latest"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
command -v docker >/dev/null || { echo "Docker is not available on this machine."; exit 1; }

# A private repo needs a token; keep it beside (not inside) the data folder, readable by root only.
TOKEN_FILE="$BASE/.restaurant-index-token"
mkdir -p "$BASE"
if [ -n "${GH_TOKEN:-}" ]; then (umask 077; printf '%s' "$GH_TOKEN" > "$TOKEN_FILE"); fi
if [ -s "$TOKEN_FILE" ]; then
  URL="https://api.github.com/repos/$OWNER_REPO/tarball/$BRANCH"
  AUTH=(-H "Authorization: Bearer $(cat "$TOKEN_FILE")")
else
  URL="https://codeload.github.com/$OWNER_REPO/tar.gz/refs/heads/$BRANCH"
  AUTH=()
fi

say "Downloading $OWNER_REPO ($BRANCH)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
if ! curl -fsSL ${AUTH[@]+"${AUTH[@]}"} "$URL" | tar -xz -C "$tmp"; then
  echo "Download failed. For a private repo, run the install with GH_TOKEN set (see the top of this script)."
  exit 1
fi
rm -rf "$SRC" && mv "$tmp"/*/ "$SRC"

mkdir -p "$DATA"
chown -R 99:100 "$DATA" 2>/dev/null || true

# Port: keep the one chosen last time, else the first free one from 8082 (8081 is the deal app).
port_used() { (ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | awk '{print $4}' | grep -qE "[:.]$1\$"; }
if [ -f "$DATA/.port" ]; then
  PORT="$(cat "$DATA/.port")"
else
  PORT=8082
  while port_used "$PORT"; do PORT=$((PORT + 1)); done
  echo "$PORT" > "$DATA/.port"
fi

say "Building the image (first time takes a minute or two)"
docker build -q -t "$IMAGE" "$SRC" >/dev/null

say "Starting on port $PORT"
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --restart unless-stopped \
  -p "$PORT:8080" -v "$DATA:/data" -e TZ=Europe/Oslo "$IMAGE" >/dev/null

ip="$(ip route get 1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')"
say "Done: http://${ip:-<server-ip>}:$PORT"
echo "First start loads the bundled snapshot (Trondheim and Ålesund)."
echo "Add your Apify token under Sources to turn on the monthly Google and Tripadvisor refresh."
