#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
app=$root/upstream
test -f "$app/config.json" || { echo "请先初始化论坛。" >&2; exit 1; }
npm ci --prefix "$root/oidc" --ignore-scripts --no-audit --no-fund
target=$app/node_modules/nodebb-plugin-tongpin-oidc
if [ -e "$target" ] || [ -L "$target" ]; then
  test "$(readlink "$target" || true)" = "$root/oidc" || { echo "插件目录已被占用。" >&2; exit 1; }
else
  ln -s "$root/oidc" "$target"
fi
cd "$app"
./nodebb activate nodebb-plugin-tongpin-oidc
