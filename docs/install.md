# インストールと初回セットアップ

[README に戻る](../README.md)

## 動作環境

- Python 3.10 系
- conda環境名: `tranosuke`
- Hugging Face アカウント
- `pyannote/speaker-diarization-community-1` の利用規約への同意

## インストール

### かんたんな入れ方（おすすめ）

このリポジトリを取得したフォルダで、次を実行します。

```bash
./install.sh      # Linux / Mac（Windows は install.bat をダブルクリック）
./start.sh        # 起動（Windows は start.bat）
./update.sh       # 更新（Windows は update.bat）
```

- Python の環境を作る道具 [uv](https://docs.astral.sh/uv/) がなければ、自動で入れます。Python 3.10 も uv が用意するので、別に入れる必要はありません。
- PyTorch は、NVIDIA の GPU とドライバの版を見て、CUDA 12.8 版・12.6 版・CPU 版から選びます（Mac は通常版で、Apple GPU も使えます）。`./install.sh cpu` のように指定もできます。選んだ種類は `.torch-variant` に残り、`update.sh` でも同じものを使います。
- 音素アラインメントの `pydomino` はソースからビルドするので、`cmake` と C++ コンパイラが必要です（Ubuntu: `sudo apt install build-essential cmake`、Mac: `xcode-select --install` と `brew install cmake`、Windows: Visual Studio Build Tools の「C++ によるデスクトップ開発」と CMake）。うまくいかないときは、下の「pydomino のビルド」を見てください。
- 以前の方法（venv + pip）で入れた環境があれば、`start.sh` / `start.bat` はそちらも使えます。

### pip で入れる場合

```bash
pip install -r requirements.txt
pip install git+https://github.com/DwangoMediaVillage/pydomino
```

#### GPU（CUDA）を使う場合

先に CUDA 版の `torch` / `torchaudio` だけを PyTorch のインデックスから入れ、残りは PyPI から入れます。  
`cu128` の部分は、サーバーの NVIDIA ドライバに合わせて `cu126` などに変えてください。

```bash
pip install torch==2.9.0 torchaudio==2.9.0 --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
pip install git+https://github.com/DwangoMediaVillage/pydomino
```

`torchcodec` は PyPI の CPU 版を使います。CUDA 版（`+cuXXX` 付き）を入れると NVIDIA NPP ライブラリが見つからず、起動時にエラーになります。  
`torchcodec` は音声の読み込みにしか使わないため、CPU 版でも話者分離や書き起こしは GPU で動きます。

すでに CUDA 版が入っている場合は、次のように入れ替えてください。

```bash
pip show torchcodec | grep Version   # +cuXXX が付いていれば CUDA 版
pip uninstall -y torchcodec
pip install torchcodec==0.8.0 --index-url https://pypi.org/simple
```

#### setuptools のバージョン

`setuptools` 81 以降では `pkg_resources` が削除されています。`librosa==0.10.1` はこれを使うため、アラインメント時に `No module named 'pkg_resources'` で失敗します。  
`setuptools` は 81 未満にしてください。

```bash
pip install "setuptools<81"
```

#### pydomino のビルド

`pydomino` はソースからビルドされるため、`cmake` と C++ コンパイラが必要です。ビルドの途中で ONNX Runtime 1.16.3 を `github.com/microsoft/onnxruntime` のリリースからダウンロードするので、そこにアクセスできるネットワークも必要です（`Each download failed!` と出て止まる場合は、ネットワークの制限を確かめてください）。  
Ubuntu / WSL なら `sudo apt install build-essential cmake` で入ります。sudo が使えない場合は、conda-forge でビルド用の環境を作り、そのコンパイラを使います。

```bash
conda create -y -p ./buildenv -c conda-forge cxx-compiler cmake make git
export PATH=$PWD/buildenv/bin:$PATH
export CC=$PWD/buildenv/bin/x86_64-conda-linux-gnu-cc
export CXX=$PWD/buildenv/bin/x86_64-conda-linux-gnu-c++
```

`-static-libstdc++` は付けないでください。同梱の onnxruntime と libstdc++ が混在し、`pydomino.Aligner` の生成時にセグメンテーション違反で落ちます。  
conda のコンパイラでビルドすると、`pydomino_cpp*.so` が `buildenv/lib` を参照したままになります。`buildenv` を消す場合は、インストール後に参照先を外してください（システムの libstdc++ が十分新しい場合）。

```bash
SITE=$(python -c "import site;print(site.getsitepackages()[0])")
patchelf --set-rpath '$ORIGIN/_deps/onnxruntime-src/lib/' $SITE/pydomino/pydomino_cpp*.so
```

新しい GCC では `pydomino` のソースに `#include <cstdint>` が足りず、`'uint32_t' was not declared in this scope` でビルドが失敗します。  
その場合は `CXXFLAGS` で `cstdint` を読み込ませてからインストールしてください。

```bash
CXXFLAGS="-include cstdint" pip install git+https://github.com/DwangoMediaVillage/pydomino
```

##### ONNX Runtime の配布先に接続できないとき

Linux x86-64 では、展開済みの公式 ONNX Runtime 1.16.3 を使って `uv build` で wheel を作れます。以下では、`PARENT/_deps/onnxruntime-src/` に配布物の `include/` と `lib/` があり、`PYDOMINO_SRC` にサブモジュールまで取得した pydomino のソースがあるとします。

```bash
env -u DEBUG CXXFLAGS="-include cstdint" \
    CMAKE_ARGS="-DFETCHCONTENT_BASE_DIR=$PARENT/_deps -DFETCHCONTENT_FULLY_DISCONNECTED=ON" \
    uv build --wheel --python 3.10 --out-dir "$PARENT/wheels" "$PYDOMINO_SRC"
uv sync --extra cpu --no-install-package pydomino
uv pip install --python .venv/bin/python "$PARENT"/wheels/pydomino-*.whl
```

`DEBUG=release` が環境にあると、pydomino はこれを整数に変換するところで止まります。上のコマンドはビルド中だけその変数を外します。

初回起動時は、必要な辞書・モデル・公式バイナリのダウンロードに時間がかかります。

## 初回起動時の自動セットアップ

アプリ起動時に `~/.tranosuke/` を確認し、足りないものだけを自動でダウンロードします。

現在、自動取得するものは次の通りです。

- UniDic-CSJ 辞書
- `phoneme_transition_model.onnx`
- OS・CPUに合った `ffmpeg` の静的ビルド（macOS / Linux は [martin-riedl.de](https://ffmpeg.martin-riedl.de/)、Windows は [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)）
- ノイズ低減実行時のみ、DeepFilterNet の公式バイナリ

`ffmpeg` は自分でインストールする必要はありません。ダウンロードに失敗した場合だけ、システムの `ffmpeg` があればそれを使います。

## Hugging Face トークン設定

話者分離には Hugging Face のアクセストークンが必要です。

1. [Hugging Face](https://huggingface.co) でアカウントを作成
2. [pyannote/speaker-diarization-community-1](https://hf.co/pyannote/speaker-diarization-community-1) の利用規約に同意
3. [アクセストークン発行ページ](https://hf.co/settings/tokens) で `Read` 権限のトークンを作成

CLIでトークン保存:

```bash
python -m tranosuke token hf_xxx
```

## Docker

リポジトリのルートでビルドします。

```bash
docker build -f docker/Dockerfile -t tranosuke .
docker run --gpus all -p 8501:8501 tranosuke
```

## テスト

```bash
pip install pytest
pytest tests
```

`sample/` の音声を使って、wav変換と形態素解析を数秒で確認します。  
コーパス一括作成まで通す場合は、Hugging Face トークンを設定したうえで次を実行します（Whisper は `tiny` モデルを使います）。

```bash
TRANOSUKE_RUN_SLOW=1 pytest tests
```

GPU を別の処理で使っている場合は、`CUDA_VISIBLE_DEVICES=""` を付けると CPU で実行します。
