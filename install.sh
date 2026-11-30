#!/bin/bash
# とらのすけを入れる（uv を使う）。もう一度実行すると、入れ直し・更新になる。
#   ./install.sh            GPU の有無を見て、PyTorch の種類（cpu / cu126 / cu128）を選ぶ
#   ./install.sh cpu        種類を指定する（環境変数 TRANOSUKE_TORCH でも指定できる）
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv（Python の環境を作る道具、https://docs.astral.sh/uv/）を入れます"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

VARIANT="${1:-${TRANOSUKE_TORCH:-}}"
if [ -z "$VARIANT" ]; then
  if [ "$(uname)" = "Darwin" ]; then
    VARIANT=cpu  # Mac は通常版（Apple GPU の MPS も使える）
  elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
    # NVIDIA のドライバが対応する CUDA の版で選ぶ
    CUDA_VERSION=$(nvidia-smi | grep -o "CUDA Version: [0-9.]*" | grep -o "[0-9.]*$" || true)
    case "$CUDA_VERSION" in
      12.[89]* | 1[3-9]*) VARIANT=cu128 ;;
      12.[67]*) VARIANT=cu126 ;;
      *) VARIANT=cpu; echo "注意: NVIDIA のドライバが古い（CUDA $CUDA_VERSION）ので、CPU 版を入れます" ;;
    esac
  else
    VARIANT=cpu
  fi
fi
case "$VARIANT" in cpu | cu126 | cu128) ;; *) echo "PyTorch の種類は cpu / cu126 / cu128 のどれかです（$VARIANT）"; exit 1 ;; esac

echo "PyTorch の種類: $VARIANT"
if ! uv sync --extra "$VARIANT"; then
  echo ""
  echo "入れられませんでした。上のエラーを確かめてください。"
  echo "pydomino のビルドで失敗した場合は、cmake と C++ コンパイラが入っているか、"
  echo "github.com/microsoft/onnxruntime からダウンロードできるネットワークか（ビルドの途中で取ってきます）を確かめてください。"
  echo "詳しくは README の「pydomino のビルド」を見てください。"
  exit 1
fi
echo "$VARIANT" > .torch-variant
echo "入れ終わりました。./start.sh で起動します（初回は辞書とモデルのダウンロードに時間がかかります）。"
