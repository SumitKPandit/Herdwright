#!/bin/sh
# Builds docs/scene.js from this folder: one classic script, so it also runs when the page is opened as a file.
# Usage: sh docs/scene/build.sh          the script the page ships
#        CHECK=true sh docs/scene/build.sh <file>   a copy that stands still and gives `sceneStill()`, for the still pictures
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here/../scene.js}
work=$(mktemp -d)
npm install --prefix "$work" --silent --no-audit --no-fund --ignore-scripts three@0.188.0 esbuild@0.28.2
source=$(cat "$here/scene.src.js" "$here/stage.js" | shasum -a 256 | cut -d ' ' -f 1)
NODE_PATH="$work/node_modules" "$work/node_modules/.bin/esbuild" "$here/scene.src.js" --bundle --minify --format=iife --target=es2022 \
  --define:CHECK="${CHECK:-false}" --legal-comments=inline --log-level=warning --outfile="$out" \
  --banner:js="/* Built by docs/scene/build.sh with three.js 0.188.0 (MIT, docs/scene/LICENSE-three.txt); source sha256 $source */"
rm -r "$work"
echo "$out: $(gzip -9c "$out" | wc -c | tr -d ' ') bytes gzipped"
