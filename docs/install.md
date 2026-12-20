# インストールと初回セットアップ

[README に戻る](../README.md)

## 動作環境

- Python 3.10〜3.13（3.14 は、依存するライブラリの一部がまだ対応していないので入りません）
- conda環境名: `tranosuke`

## インストール

PyPI から入れます（PANDA・CAMO・EAGLE と同じ入れ方です）。音素アラインメントに使う `pydomino` は PyPI にないので（同じ名前の別のライブラリがあります）、GitHub から別に入れます。

```bash
pip install tranosuke                 # 画面とコマンドラインが使えるようになる
pip install "tranosuke[desktop]"      # 窓（デスクトップアプリ）でも使うとき
pip install "pydomino @ git+https://github.com/DwangoMediaVillage/pydomino"
```

取ってきたソースから入れるときは、このリポジトリのフォルダで `pip install .`（窓も使うなら `pip install ".[desktop]"`）にし、`pydomino` は同じく GitHub から入れます。

入れると、次の 2 つのコマンドが使えます。

| コマンド | すること |
|---|---|
| `tranosuke` | コマンドライン（`tranosuke app` で画面をブラウザに開く） |
| `tranosuke-app` | 窓（デスクトップアプリ）で開く。`[desktop]` を入れたときだけ |

`tranosuke app` は手元のサーバを動かし、[http://127.0.0.1:8770](http://127.0.0.1:8770) をブラウザで開きます（`--no-browser` で開かない、`--port` で番号を変える）。
辞書・モデル・処理の記録は、ユーザーごとのフォルダに置きます（macOS: `~/Library/Application Support/Tranosuke`、Windows: `%LOCALAPPDATA%\Tranosuke`、Linux: `~/.local/share/tranosuke`。前の版の `~/.tranosuke` があれば、そちらを使い続けます）。`--data-dir` か `TRANOSUKE_HOME` で変えられます。

取ってきたソースのまま動かすときは `python app.py` です。辞書・モデル・処理の記録はリポジトリの `.work/` に置き、ブラウザは開かずに URL だけを表示します。

Python に慣れていない人には、Mac・Windows 用に固めたアプリを [GitHub の Releases](https://github.com/Taiga-Mori/tranosuke/releases) に置きます（pydomino も入っています）。

固めたアプリは、Mac（Apple Silicon）用の `tranosuke-macos-arm64.zip`、Windows の CPU 用の `tranosuke-windows-x64-cpu.zip`、NVIDIA の GPU 用の `tranosuke-windows-x64-gpu.7z`（大きいときは `.7z.001`・`.7z.002` … に分かれます。全部を同じフォルダに置いて `.001` を 7-Zip で開きます）です。
どれも署名していないので、初めて開くときに警告が出ます。

- Mac: zip を開いて `tranosuke.app` を「アプリケーション」に移し、ダブルクリックします。「開けません」と出たら、「システム設定 → プライバシーとセキュリティ」の下のほうにある「このまま開く」を押し、もう一度開きます。
- Windows: 展開したフォルダの `tranosuke.exe` を開きます。「Windows によって PC が保護されました」と出たら、「詳細情報」→「実行」を押します。

### pydomino がないとき

`pydomino` がなくても、変換・回り込み除去・ノイズ除去・書き起こし・形態素解析・書き出し・伏せ字・LUU は使えます。
アラインメントと、それを含む処理（コーパスを作る、書き起こしの修正の「保存してやり直す」）は、始めるときに入れ方を案内して止まります。

- `pydomino` はソースからビルドするので、`cmake` と C++ コンパイラが必要です（Ubuntu: `sudo apt install build-essential cmake`、Mac: `xcode-select --install` と `brew install cmake`、Windows: Visual Studio Build Tools の「C++ によるデスクトップ開発」と CMake）。うまくいかないときは、下の「pydomino のビルド」を見てください。
- 新しい GCC では pydomino のビルドに `#include <cstdint>` が足りず失敗します。そのときは `CXXFLAGS="-include cstdint" pip install "pydomino @ git+https://github.com/DwangoMediaVillage/pydomino"` のようにして入れてください。

### GPU（CUDA）を使う場合

先に CUDA 版の `torch` / `torchaudio` だけを PyTorch のインデックスから入れ、残りは PyPI から入れます。  
`cu128` の部分は、計算機の NVIDIA ドライバに合わせて `cu126` などに変えてください。

```bash
pip install torch==2.9.0 torchaudio==2.9.0 --index-url https://download.pytorch.org/whl/cu128
pip install tranosuke
```

Apple Silicon の Mac では、そのまま `pip install tranosuke` で入れれば Apple GPU（MPS）が使えます。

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

Linux x86-64 では、展開済みの公式 ONNX Runtime 1.16.3 を使って wheel を作れます。以下では、`PARENT/_deps/onnxruntime-src/` に配布物の `include/` と `lib/` があり、`PYDOMINO_SRC` にサブモジュールまで取得した pydomino のソースがあるとします。

```bash
env -u DEBUG CXXFLAGS="-include cstdint" \
    CMAKE_ARGS="-DFETCHCONTENT_BASE_DIR=$PARENT/_deps -DFETCHCONTENT_FULLY_DISCONNECTED=ON" \
    pip wheel --no-deps --wheel-dir "$PARENT/wheels" "$PYDOMINO_SRC"
pip install "$PARENT"/wheels/pydomino-*.whl
```

`DEBUG=release` が環境にあると、pydomino はこれを整数に変換するところで止まります。上のコマンドはビルド中だけその変数を外します。

初回起動時は、必要な辞書・モデル・公式バイナリのダウンロードに時間がかかります。

## 初回起動時の自動セットアップ

アプリ起動時に、辞書・モデルを置くフォルダ（上の「インストール」を参照）を確認し、足りないものだけを自動でダウンロードします。

現在、自動取得するものは次の通りです。

- UniDic-CSJ 辞書
- `phoneme_transition_model.onnx`
- OS・CPUに合った `ffmpeg` **9.1** の静的ビルド（macOS / Linux は [martin-riedl.de](https://ffmpeg.martin-riedl.de/)、Windows は [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)）。
  版を固定しているのは、版によって `afftdn`（CPU のノイズ除去）の効き方と遅れが変わるためです
- GPU・MPS でノイズ除去を使うときだけ、MossFormerGAN の重み（`alibabasglab/MossFormerGAN_SE_16K`、Apache-2.0、38MB）

`ffmpeg` は自分でインストールする必要はありません。ダウンロードに失敗した場合だけ、システムの `ffmpeg` があればそれを使います。

## Hugging Face トークン設定

とらのすけが使うモデルはすべて、アカウントも利用条件への同意も要りません。トークンの設定は不要です。
自分で用意した、取得に許可の要るモデルを使う場合だけ、次のように保存できます。

```bash
python -m tranosuke token hf_xxx
```

## Docker

リポジトリのルートでビルドします。

```bash
docker build -f docker/Dockerfile -t tranosuke .
docker run --gpus all -p 8770:8770 tranosuke
```

## テスト

```bash
pip install pytest
pytest tests
```

`sample/` の音声を使って、wav変換と形態素解析を数秒で確認します。  
コーパス一括作成まで通す場合は、次を実行します（Whisper は `tiny` モデルを使います）。

```bash
TRANOSUKE_RUN_SLOW=1 pytest tests
```

GPU を別の処理で使っている場合は、`CUDA_VISIBLE_DEVICES=""` を付けると CPU で実行します。
