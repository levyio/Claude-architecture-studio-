#!/usr/bin/env sh
# AI Architecture Studio — one-step installer (macOS and Linux).
#
#   From a clone:      ./install.sh
#   Without a clone:   curl -fsSL https://raw.githubusercontent.com/levyio/Claude-architecture-studio-/main/install.sh | sh
#
# What it does, in order:
#   1. gets the repository (only when run without a clone)
#   2. makes sure `uv` is available (asks before installing it)
#   3. installs the studio into an isolated environment inside the repo (.venv)
#   4. runs `studio setup`: your profile and a private credentials file
#   5. checks the installation and builds the reference room as a self-test
#
# It installs nothing system-wide except, with your consent, uv and a small
# `studio` launcher in ~/.local/bin. Nothing is sent anywhere.
#
# Options:  --yes        no questions, take defaults
#           --no-render  skip the headless Blender module (large download)
#           --no-demo    skip the reference-room self-test
#           --dir PATH   where to clone when run without a clone
set -eu

REPO_URL="https://github.com/levyio/Claude-architecture-studio-"
YES=0; RENDER=1; DEMO=1; TARGET="${ARCHSTUDIO_DIR:-$HOME/architecture-studio}"
while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) YES=1 ;;
    --no-render) RENDER=0 ;;
    --no-demo) DEMO=0 ;;
    --dir) shift; TARGET="$1" ;;
    -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say()  { printf '\n\033[1m%s\033[0m\n' "$1"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
note() { printf '  %s\n' "$1"; }
die()  { printf '\n\033[31m✗ %s\033[0m\n' "$1" >&2; exit 1; }

# Prompts read from the terminal even when the script itself arrives on stdin (curl | sh).
if [ "$YES" -eq 0 ] && [ ! -t 0 ]; then
  if [ -r /dev/tty ] && ( : </dev/tty ) 2>/dev/null; then TTY=/dev/tty; else YES=1; TTY=""; fi
else
  TTY=""
fi
confirm() {  # confirm "question" default(y|n)
  [ "$YES" -eq 1 ] && { [ "$2" = "y" ]; return; }
  printf '  %s [%s] ' "$1" "$2"
  if [ -n "$TTY" ]; then read -r answer <"$TTY" || answer=""; else read -r answer || answer=""; fi
  answer="${answer:-$2}"
  case "$answer" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

# ── 1. Repository ────────────────────────────────────────────────────────────
SCRIPT_DIR=""
case "$0" in */*) SCRIPT_DIR="$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)" ;; esac
if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/pyproject.toml" ] && [ -d "$SCRIPT_DIR/src/archstudio" ]; then
  REPO="$SCRIPT_DIR"
elif [ -f "./pyproject.toml" ] && [ -d "./src/archstudio" ]; then
  REPO="$(pwd)"
else
  say "1/5 · Getting the studio"
  command -v git >/dev/null 2>&1 || die "git is needed to download the studio. Install git and run this again."
  if [ -d "$TARGET/.git" ]; then
    note "Updating the existing copy in $TARGET"
    git -C "$TARGET" pull --ff-only || note "Could not update (local changes?). Continuing with what is there."
  else
    git clone --depth 1 "$REPO_URL" "$TARGET" || die "Could not clone $REPO_URL"
  fi
  REPO="$TARGET"
fi
cd "$REPO"
ok "Studio folder: $REPO"

# ── 2. uv ────────────────────────────────────────────────────────────────────
say "2/5 · Python tooling (uv)"
PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"; export PATH
if command -v uv >/dev/null 2>&1; then
  ok "uv found: $(uv --version)"
else
  note "uv manages the studio's isolated Python environment. It is not installed."
  note "The official installer is https://astral.sh/uv/install.sh (installs to ~/.local/bin)."
  if confirm "Install uv now?" y; then
    command -v curl >/dev/null 2>&1 || die "curl is needed to install uv. Install curl, or install uv yourself: https://docs.astral.sh/uv/"
    curl -LsSf https://astral.sh/uv/install.sh | sh || die "uv installation failed."
    command -v uv >/dev/null 2>&1 || die "uv was installed but is not on PATH. Open a new terminal and run ./install.sh again."
    ok "uv installed: $(uv --version)"
  else
    die "uv is required. Install it (https://docs.astral.sh/uv/) and run ./install.sh again."
  fi
fi

# ── 3. Environment ───────────────────────────────────────────────────────────
say "3/5 · Installing the studio (isolated, inside this folder)"
EXTRAS=""
HAVE_BLENDER=0
if command -v blender >/dev/null 2>&1 || [ -d "/Applications/Blender.app" ]; then HAVE_BLENDER=1; fi
if [ "$RENDER" -eq 1 ] && [ "$HAVE_BLENDER" -eq 1 ]; then
  ok "Desktop Blender found: renders will use it (headless module not needed)."
elif [ "$RENDER" -eq 1 ]; then
  note "No desktop Blender found. The studio can install Blender as a Python module (bpy) for renders."
  note "It is a large download (several hundred MB) and needs no display."
  if confirm "Install the headless Blender module?" y; then EXTRAS="--extra render"; fi
fi
# shellcheck disable=SC2086
uv sync --quiet $EXTRAS || {
  [ -n "$EXTRAS" ] || die "Dependency installation failed. See the message above."
  note "The headless Blender module is not available for this platform. Continuing without it."
  uv sync --quiet || die "Dependency installation failed. See the message above."
}
ok "Environment ready: $REPO/.venv"

LAUNCHER="$HOME/.local/bin/studio"
if [ ! -e "$LAUNCHER" ] || grep -q "archstudio launcher" "$LAUNCHER" 2>/dev/null; then
  if confirm "Add a 'studio' command to ~/.local/bin so it works from any folder?" y; then
    mkdir -p "$HOME/.local/bin"
    printf '#!/usr/bin/env sh\n# archstudio launcher (created by install.sh; safe to delete)\nexec uv run --quiet --project "%s" studio "$@"\n' "$REPO" > "$LAUNCHER"
    chmod 755 "$LAUNCHER"
    ok "Launcher: $LAUNCHER"
    case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) note "Add ~/.local/bin to your PATH to use it." ;; esac
  fi
fi
STUDIO="uv run --quiet studio"

# ── 4. Setup: profile and credentials ────────────────────────────────────────
say "4/5 · Setting up your studio"
if [ "$YES" -eq 1 ]; then
  $STUDIO --yes setup
  note "Defaults were used. Personalise any time with: studio setup"
elif [ -n "$TTY" ]; then
  $STUDIO setup <"$TTY"
else
  $STUDIO setup
fi

# ── 5. Check and self-test ───────────────────────────────────────────────────
say "5/5 · Checking the installation"
$STUDIO doctor || note "Some checks need attention (see above). The core may still work."
if [ "$DEMO" -eq 1 ] && confirm "Build the reference room now as a self-test (about a minute)?" y; then
  $STUDIO --yes demo
fi

say "Installed."
note "Your credentials file:  $($STUDIO secrets path)"
note "Start a project:        studio start        (or: cd \"$REPO\" && uv run studio start)"
note "With Claude Code:       cd \"$REPO\" && claude     then type /studio-start"
note "Everything else:        studio --help   ·   docs/INSTALL.md"
