#!/usr/bin/env sh
# Copies the joinery core (CSS and framework-free behaviors) into src/unsaid/static/joinery/.
# joinery is not on npm yet, so unsaid ships a pinned copy. Run it again to update:
#   scripts/vendor-joinery.sh ../joinery
set -eu
src="${1:?usage: scripts/vendor-joinery.sh <path to a joinery checkout>}"
core="$src/packages/core"
dest="$(dirname "$0")/../src/unsaid/static/joinery"
[ -f "$core/css/joinery.css" ] || { echo "no joinery core in $src" >&2; exit 1; }
rm -rf "$dest"
mkdir -p "$dest"
cp -R "$core/css" "$core/behaviors" "$dest/"
cp "$src/LICENSE" "$dest/LICENSE"
version="$(sed -n 's/^ *"version": *"\([^"]*\)".*/\1/p' "$core/package.json" | head -n 1)"
commit="$(git -C "$src" rev-parse --short HEAD 2>/dev/null || echo unknown)"
printf 'joinery %s (CodeCaroS/joinery@%s), packages/core\n' "$version" "$commit" > "$dest/VERSION"
cat "$dest/VERSION"
