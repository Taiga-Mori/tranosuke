#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

if [ -x .venv/bin/python ]; then
  # install.sh（uv）で入れた環境
  .venv/bin/python app.py "$@"
elif [ -x venv/bin/python ]; then
  # 以前の入れ方（venv + pip）
  venv/bin/python app.py "$@"
else
  echo "まだ入っていません。先に ./install.sh を実行してください。"
  exit 1
fi
