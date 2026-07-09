#!/usr/bin/env bash
# 指定した都道府県のデータ取得〜STL 生成をまとめて実行する。
#   npm run generate -- 13
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: npm run generate -- <都道府県コード 01〜47>" >&2
  exit 1
fi

PREF="$1"
cd "$(dirname "$0")/.."

npx tsx scripts/fetch-boundaries.ts "$PREF"
python3 scripts/gen_stl.py "$PREF"
python3 scripts/gen_frame.py "$PREF"
