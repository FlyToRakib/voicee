#!/usr/bin/env bash
# Installs what is missing, then starts Voicee and opens it in your browser.
#   ./start.sh [--cpu] [--no-browser] [--yes] [--setup-only]
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
cpu=0 browser=1 yes=0 setup=0
for option in "$@"; do
  case "$option" in
    --cpu) cpu=1 ;;
    --no-browser) browser=0 ;;
    --yes) yes=1 ;;
    --setup-only) setup=1 ;;
    *) echo "Unknown option: $option"; exit 2 ;;
  esac
done
step() { printf '\n  %s\n' "$1"; }

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  step "Voicee needs uv, a small free tool that installs Python packages (https://docs.astral.sh/uv)."
  if [ "$yes" = 0 ]; then
    read -r -p "  Install it now? [Y/n] " answer
    case "$answer" in "" | y | Y | yes) ;; *) echo "  Setup stopped."; exit 1 ;; esac
  fi
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

variant=cpu
if [ "$cpu" = 0 ] && command -v nvidia-smi >/dev/null; then variant=cuda; fi

# Installs a locked Python environment. Skipped when nothing has changed since last time.
install_python() {
  local folder="$1" label="$2"
  shift 2
  local want
  want="$(cksum <"$folder/uv.lock") $*"
  if [ "$(cat "$folder/.venv/.voicee" 2>/dev/null)" = "$want" ]; then return; fi
  step "$label"
  uv sync --project "$folder" --python 3.12 --locked "$@"
  echo "$want" >"$folder/.venv/.voicee"
}
install_python "$root/server" "Installing the Voicee server" --no-dev --inexact
install_python "$root/engines/kokoro" "Installing the Kokoro engine ($variant). This can take a while, once" --extra "$variant"

# Builds the web app when it is missing or its source is newer.
web="$root/web"
if [ ! -f "$web/dist/index.html" ] ||
  [ -n "$(find "$web/src" "$web/public" "$web/index.html" "$web/pnpm-lock.yaml" -newer "$web/dist/index.html" -print -quit)" ]; then
  step "Building the web app"
  major="$(node --version 2>/dev/null | sed -E 's/^v([0-9]+).*/\1/' || true)"
  # Without a recent Node.js, a private copy is used and nothing is added to the system.
  if [ "${major:-0}" -ge 22 ]; then run=(npx); else run=(uv tool run --from 'nodejs-wheel==22.*' npx); fi
  (
    cd "$web"
    export CI=true
    "${run[@]}" --yes pnpm@11.28.5 install --frozen-lockfile
    "${run[@]}" --yes pnpm@11.28.5 run build
  )
fi

if [ "$setup" = 1 ]; then step "Voicee is installed."; exit 0; fi
options=()
if [ "$browser" = 1 ]; then options+=(--open); fi
exec "$root/server/.venv/bin/python" -m voicee ${options[@]+"${options[@]}"}
