#!/bin/sh
# Builds docs/scene.js from this folder: one classic script, so it also runs when the page is opened as a file.
# Without an argument it writes the script the page ships. With CHECK set to true and a file name it writes a copy that
# stands still and hands over its first frame, for the still pictures.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here/../scene.js}
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
npm install --prefix "$work" --silent --no-audit --no-fund --ignore-scripts three@0.188.0 esbuild@0.28.2
source=$(cat "$here/scene.src.js" "$here/stage.js" | shasum -a 256 | cut -d ' ' -f 1)
NODE_PATH="$work/node_modules" "$work/node_modules/.bin/esbuild" "$here/scene.src.js" --bundle --minify --format=iife --target=es2022 \
  --define:CHECK="${CHECK:-false}" --legal-comments=inline --log-level=warning --outfile="$out" \
  --banner:js="/* Built by docs/scene/build.sh with three.js 0.188.0 (MIT, docs/scene/LICENSE-three.txt); source sha256 $source */"
echo "$out: $(gzip -9c "$out" | wc -c | tr -d ' ') bytes gzipped"
