#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

git pull
if [ -f .torch-variant ] && command -v uv >/dev/null 2>&1; then
  # install.sh（uv）で入れた環境を、同じ PyTorch の種類で更新する
  uv sync --extra "$(cat .torch-variant)"
fi
