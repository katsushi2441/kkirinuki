#!/usr/bin/env bash
# 配布物 zip（HEAD の git archive。.env・outputs・見本の動画・公開デモの設定は .gitignore で入らない）。  bash scripts/build_package.sh <出力先.zip>
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:?出力先の zip を渡してください}"
.venv/bin/python -m py_compile kkirinuki/engine.py app/server.py
git archive --format=zip --prefix=kkirinuki/ -o "$OUT" HEAD
unzip -l "$OUT" | tail -1; echo "$OUT"
