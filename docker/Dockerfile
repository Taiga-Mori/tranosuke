# ===============================
# CUDA対応 + Python 3.10 + CPU fallback
# ===============================
FROM nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04

# Python 3.10 と pip をインストール
RUN apt-get update && apt-get install -y \
    python3.10 \
    python3-pip \
    python3.10-venv \
    git \
    cmake \
    build-essential \
    python3.10-dev \
    libffi-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

RUN update-alternatives --install /usr/bin/python python /usr/bin/python3.10 1

# 作業ディレクトリ
WORKDIR /tranosuke


# ビルドはリポジトリのルートで実行する: docker build -f docker/Dockerfile -t tranosuke .
# アプリ本体をコピーして、そのまま入れる（依存は pyproject.toml に書いてある）
COPY . .
RUN pip --default-timeout=10000 install --no-cache-dir . \
    && pip --default-timeout=10000 install --no-cache-dir "pydomino @ git+https://github.com/DwangoMediaVillage/pydomino"

# 画面は 8770 番で開く。コンテナの外から見るため 0.0.0.0 で待ち受ける
EXPOSE 8770
CMD ["python", "app.py", "--host", "0.0.0.0", "--no-browser"]