#!/usr/bin/env bash
# Regenerate docs/screenshots/ on a virtual display, in English and French.
#
# Run from the development shell, which provides every tool used here:
#   nix develop --command ./scripts/take-screenshots.sh
#
# Nothing reaches the real session: the settings live in memory, the session
# bus is private, printing only offers "Print to File", and a stand-in
# scanimage lists one neutral flatbed scanner, so no local device or printer
# name ends up in a picture. No scanner, Orca, or accessibility bus is needed.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
output="${1:-$root/docs/screenshots}"
width=1200
height=760

for command in Xvfb dbus-run-session import glib-compile-schemas msgfmt \
  tesseract unpaper pdftoppm; do
  command -v "$command" >/dev/null || {
    echo "take-screenshots: $command is missing; run it from 'nix develop'" >&2
    exit 1
  }
done

work="$(mktemp -d)"
cleanup() {
  [[ -n "${display_pid:-}" ]] && kill "$display_pid" 2>/dev/null || true
  rm -rf "$work"
}
trap cleanup EXIT

mkdir -p "$work/schemas" "$work/home" "$work/runtime" "$work/bin" "$work/locale"
chmod 700 "$work/runtime"
cp "$root"/scanocr/data/*.gschema.xml "$work/schemas/"
glib-compile-schemas --strict "$work/schemas"
for catalog in "$root"/po/*.po; do
  language="$(basename "$catalog" .po)"
  mkdir -p "$work/locale/$language/LC_MESSAGES"
  msgfmt --check -o "$work/locale/$language/LC_MESSAGES/scanocr.mo" "$catalog"
done

cat >"$work/bin/scanimage" <<'SCANNER'
#!/bin/sh
# Stand-in for SANE: one neutral flatbed scanner, never acquired from.
case "$*" in
  --version) echo 'scanimage (screenshot stand-in)' ;;
  *--formatted-device-list*) printf 'screenshot:flatbed\tFlatbed Scanner\n' ;;
  *--help*)
    echo '    --mode Color|Gray|Lineart [Color]'
    echo '    --resolution 75|150|300|600dpi [300]'
    ;;
  *) echo 'screenshot scanner: acquisition is not available' >&2; exit 1 ;;
esac
SCANNER
chmod 755 "$work/bin/scanimage"

# Xvfb picks a free display and reports it once it accepts connections.
Xvfb -displayfd 1 -screen 0 "${width}x${height}x24" -nolisten tcp \
  >"$work/display" 2>/dev/null &
display_pid=$!
for _ in $(seq 100); do
  [[ -s "$work/display" ]] && break
  sleep 0.1
done
[[ -s "$work/display" ]] || { echo "take-screenshots: Xvfb did not start" >&2; exit 1; }

export DISPLAY=":$(head -n1 "$work/display")"
export HOME="$work/home"
export XDG_RUNTIME_DIR="$work/runtime"
export XDG_CONFIG_HOME="$work/home/.config"
export XDG_CACHE_HOME="$work/home/.cache"
export GSETTINGS_BACKEND=memory
export GSETTINGS_SCHEMA_DIR="$work/schemas"
export SCANOCR_LOCALE_DIR="$work/locale"
export GTK_PRINT_BACKENDS=file
export GDK_BACKEND=x11
export GTK_A11Y=none
export NO_AT_BRIDGE=1
export PATH="$work/bin:$PATH"
export LANG=C.UTF-8
unset WAYLAND_DISPLAY

mkdir -p "$output"
for language in en fr; do
  dbus-run-session -- python3 "$root/scripts/screenshots.py" "$language" "$output"
done
