# とらのすけ

<img src="asset/tranosuke.png" alt="とらのすけ" width="200">

研究用の日本語音声コーパス作成アプリです。  
メディア変換、ノイズ低減、話者分離つきIPU書き起こし、形態素解析、音素・単語アラインメント、コーパス一括作成を、GUI とコマンドラインの両方から扱えます。

## 主な機能

1. メディアファイルを wav に変換
2. 音声・動画のノイズを低減
3. pyannote + faster-whisper / Ruby-ASR による話者分離つきIPU書き起こし
   - 録音の種類（全員を1本の音声で録ったか、1人1マイクか）を自動で判定し、1人1マイクなら話者分離の代わりにマイクごとに書き起こします。ほかの人の声の回り込みも取り除きます（MaAI）
4. MeCab + UniDic-CSJ による形態素解析
5. pydomino による音素・モーラ・単語のアラインメント
6. コーパスCSV一括作成
7. ELAN（.eaf）・Praat（.TextGrid）・会話分析の書式への書き出しと、基礎統計量
8. キュー（複数の音声を登録しておき、1つずつ順番に自動で処理する）

LUU作成コードとCLIコマンドは残していますが、現在のGUIと通常のコーパス一括作成ではLUUは出力しません。

## 現在の構成

- [tranosuke/media.py](tranosuke/media.py): メディア変換
- [tranosuke/denoise.py](tranosuke/denoise.py): ノイズ低減
- [tranosuke/recording.py](tranosuke/recording.py): 録音の種類に応じて、書き起こし用の音声をそろえる
- [tranosuke/channels.py](tranosuke/channels.py): 複数チャンネルの録り方の判定
- [tranosuke/bleed.py](tranosuke/bleed.py): 回り込みの除去（[tranosuke/third_party/maai_bleed/](tranosuke/third_party/maai_bleed/) を使う）
- [tranosuke/transcription.py](tranosuke/transcription.py): IPU書き起こし
- [tranosuke/morphology.py](tranosuke/morphology.py): 形態素解析
- [tranosuke/alignment.py](tranosuke/alignment.py): 音素・単語アラインメント
- [tranosuke/luu.py](tranosuke/luu.py): LUU作成コード
- [tranosuke/corpus.py](tranosuke/corpus.py): 一括コーパス作成
- [tranosuke/gui.py](tranosuke/gui.py): Streamlit GUI
- [tranosuke/cli.py](tranosuke/cli.py): CLI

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

## GUI の使い方

```bash
python app.py
```

または

```bash
python -m tranosuke gui
```

ポートは既定で8501を使い、使用中なら8502、8503…と空いているポートを自動で使います。  
ポートを指定する場合は `--port` を付けます（`start.sh` / `start.bat` でも同じです）。

```bash
python app.py --port 8600
```

指定したポートが使用中の場合は、エラーを表示して終了します。

<img src="asset/gui_corpus.png" alt="GUI のコーパス作成タブ" width="700">

GUIでは以下のタブを使えます。

- `wav変換`
- `ノイズ低減`
- `IPU書き起こし`
- `形態素解析`
- `アラインメント`
- `コーパス作成`

`IPU書き起こし` と `コーパス作成` では処理デバイスを選択できます。GPUを使う場合はGUI上で対象GPUを選びます。Apple Silicon の Mac では `Apple GPU (MPS)` を選べます（`自動` でも MPS を使います）。  
書き起こしモデルは次の4つと、自分で学習したモデル（下記「自分で学習したモデルを使う」）から選べます。

| モード | モデル | `--model-name` | ビーム幅 |
| --- | --- | --- | --- |
| Ruby-ASR 字幕向け（subtitle、既定） | [Ruby-ASR-1.7B](https://huggingface.co/hshispeech/Ruby-ASR-1.7B) の `subtitle` | `ruby-subtitle` | 使わない |
| Ruby-ASR 逐語向け（verbatim） | [Ruby-ASR-1.7B](https://huggingface.co/hshispeech/Ruby-ASR-1.7B) の `verbatim` | `ruby-verbatim` | 使わない |
| Whisper turbo（スピード優先） | Whisper turbo | `turbo` | 5 |
| Whisper large-v3（クオリティ優先） | Whisper large-v3 | `large-v3` | 10 |

### 自分で学習したモデルを使う

自分で追加学習（FT）したモデルも、モデルのフォルダに `tranosuke.yaml` を置くだけで選べるようになります。とらのすけのフォルダの `models/<好きな名前>/`（git には入りません）か `~/.tranosuke/models/<好きな名前>/` に置くと、GUI の選択肢に「（自分のモデル: 名前）」として出て、CLI では `--model-name <名前>` で使えます。別の場所に置く場合は、`~/.tranosuke/config.yaml` にフォルダを書きます。

```yaml
CUSTOM_ASR_MODELS:
  - /path/to/my-model
```

`tranosuke.yaml` の例です。

```yaml
name: my-model          # 省略するとフォルダ名。英数字と . _ - だけ
label: 日常会話向けに学習したモデル   # GUI に出す名前（省略すると name）
backend: qwen3-asr      # qwen3-asr（Qwen3-ASR・Ruby-ASR を追加学習したもの）か faster-whisper
language: Japanese      # 省略すると画面や --language の指定に従う
max_new_tokens: 256     # qwen3-asr のときの最大出力トークン数（省略すると 256）
beam_size: 5            # faster-whisper のときのビーム幅（省略すると 5）
postprocess:            # 書き起こしの後処理。上から順に適用する
  - unwrap: '[(（]L\s+([^()（）]+)[)）]'   # (L テキスト) → テキスト（( ) で囲んだ部分を残す）
  - remove: '[(（]\s*L\s*[)）]'            # (L) を消す
  - replace: '\(F ([^)]*)\)'               # (F えー) → えー
    with: '\1'
```

- `backend: qwen3-asr` のフォルダは、Qwen3-ASR と同じ形式（`config.json` と重みのファイル）にします。LoRA で学習した場合は、統合した重みを置いてください。
- `backend: faster-whisper` のフォルダは、faster-whisper（CTranslate2）の形式に変換したものにします。
- 後処理は正規表現だけで書きます（Python のコードは書けません）。モデルが出すタグや記号は、後段の形態素解析と音素アラインメントで扱えないので、ここで消すか中身だけにしてください。後処理のあとに括弧などが残っていると、書き起こしのときに注意を表示します。
- `tranosuke models` で、使えるモデルと、書き方の誤りなどで読み込めなかったモデルを一覧できます。
- `tranosuke check-model <モデルのフォルダ> [音声...]` で、音声（省くと `sample/sample.wav`）を 10 秒ずつ書き起こし、モデルの生の出力と後処理後の文を並べて表示します。`tranosuke.yaml` の後処理を書いたら、これで確かめてください。

Ruby-ASR は Qwen3-ASR-1.7B を日本語向けに追加学習したモデルです。千葉3人会話コーパスで試したところ、Whisper large-v3 より誤りが少なく、処理も大幅に速くなりました（下記「Ruby-ASR について」）。

`最小IPU長 秒` より短い区間は書き起こさずに捨てます（既定 0.1 秒）。  
`話者は1人` にチェックを入れると、CLI の `--single-speaker` と同じく全区間を同じ話者として扱います。  

### 録音の種類と回り込みの除去

`IPU書き起こし` と `コーパス作成` では、録音の種類を選べます（CLI では `--recording`）。

| 録音の種類 | `--recording` | 扱い方 |
| --- | --- | --- |
| 自動で判定する（既定） | `auto` | 複数チャンネルのファイルなら、音から録り方を判定します（下記） |
| 全員を1本の音声で録った | `mixed` | 全チャンネルを混ぜて、話者分離して書き起こします（従来の動き） |
| 1つのファイルの各チャンネルが1人ずつのマイク | `channels` | チャンネルごとに書き起こします。話者はチャンネル順に A、B、C … です |
| 話者ごとに別々のファイル | `files` | 話者ごとのファイルを順に指定します（GUI では1行に1つ）。話者は指定した順に A、B、C … です |

`自動で判定する` では、複数チャンネルのファイルを「同じ音の複製」（カメラの音声に多い）、「同じ場所の複数マイク」（ステレオマイクや会場の録音機）、「1人1マイク」（ピンマイクなど）のどれかに判定します。1人1マイクのときだけチャンネルごとに書き起こし、それ以外は混ぜて話者分離します。判定がまちがっているときは、正しい種類を選んでください。どう扱ったかは、作業用フォルダの `recording.json` に残ります。

1人1マイクのときは、ほかの人の声が自分のマイクに入る「回り込み」を取り除いてから書き起こします（[MaAI](https://github.com/MaAI-Kyoto/MaAI) の回り込み除去。重なって話している区間でも本人の声を残します）。取り除かない場合は、GUI のチェックを外すか、CLI で `--no-bleed-removal` を付けます。回り込みを取り除いた音声は `*_clean.wav`（16 kHz）に保存し、アラインメントにも話者ごとのこの音声を使います。ノイズ低減を行う場合は、回り込みの除去のあとに行います。

画面右上の `とらのすけを終了` から、とらのすけを終了できます（処理中の作業は止まります）。

### 書き起こしの修正

`書き起こしの修正` では、作業用フォルダの IPU.csv を表で直せます。IPU を選ぶとその部分の音声を聞けます（1人1マイクではその人の音声）。`保存して、形態素解析とアラインメントをやり直す` を押すと、元の IPU.csv を `IPU.csv.<日時>.bak` に控えてから保存し、形態素解析・アラインメント・書き出し・基礎統計量を作り直します。数字や記号は、形態素解析で扱えるように読みに直して保存します。

### 文脈（任意）

`IPU書き起こし` と `コーパス作成` の `文脈` に、話題や人名・地名・専門用語を書いておくと、書き起こしの手がかりになります（CLI では `--context "歯磨きの話。フッ素、歯間ブラシ"` か `--context-file context.txt`）。Ruby-ASR などの Qwen3-ASR 系ではモデルに文脈として渡し、Whisper では書き出しの指示の前に付けます。書いた言葉に引っぱられて、言っていない語が出ることもあるので、短く必要なものだけにしてください。

### キュー（順番に自動で処理）

たくさんの音声を処理するときは、`IPU書き起こし` か `コーパス作成` の画面で設定を決めて `キューに追加` を押し、音声ごとに登録します。`キュー` の画面で `処理を開始` を押すと、登録した順に1つずつ処理します。

- 処理は画面とは別のプロセスで進むので、画面でほかの作業をしたり、ブラウザのタブを閉じたりしてもかまいません（とらのすけを終了すると止まります）。
- 1つが失敗しても次へ進みます。失敗・中断したジョブは `選んだジョブをやり直す` で待ちに戻せます。
- 登録したジョブは `~/.tranosuke/queue/` に保存されるので、とらのすけを閉じても残ります。各ジョブのログは `~/.tranosuke/queue/logs/` にあります。
`書き起こしの前に音量をそろえる` にチェックを入れると、CLI の `--normalize-volume` と同じく作業用 wav の音量をそろえます。

## CLI の使い方

### 1. メディアを wav に変換

```bash
python -m tranosuke convert input.mp4
```

出力:

- 全チャンネルを混ぜたモノラルwav
- 複数チャンネルならチャンネルごとのwav

チャンネル別出力を止めたい場合:

```bash
python -m tranosuke convert input.mp4 --no-split-channels
```

### 2. ノイズを低減

```bash
python -m tranosuke denoise input.wav
```

動画やmp3などを渡した場合は、まず48kHzモノラルwavに変換してからノイズ低減します。  
この機能を初めて使うときだけ、DeepFilterNet の公式バイナリを自動ダウンロードします。

### 3. IPU書き起こし

```bash
python -m tranosuke transcribe input.wav
```

既定では Ruby-ASR の `ruby-subtitle` で書き起こします。

GPUを指定する場合:

```bash
python -m tranosuke transcribe input.wav --device cuda --device-index 0
```

Apple Silicon の Mac で GPU（MPS）を使う場合:

```bash
python -m tranosuke transcribe input.wav --device mps
```

MPS で動くのは話者分離（pyannote）と Ruby-ASR です。Whisper（faster-whisper）は MPS に対応していないため、MPS を選んでも CPU で動きます。音素アラインメントとノイズ低減は常に CPU です。

話者ごとに別々のファイルで録った場合（話者は指定した順に A、B、C）:

```bash
python -m tranosuke transcribe speakerA.wav speakerB.wav speakerC.wav --recording files
```

1つのファイルの各チャンネルが1人ずつのマイクの場合（`--recording auto` でも判定されます）:

```bash
python -m tranosuke transcribe meeting.wav --recording channels
```

Ruby-ASR の逐語向けを使う場合:

```bash
python -m tranosuke transcribe input.wav --model-name ruby-verbatim
```

Whisper を使う場合（GUI の「Whisper large-v3（クオリティ優先）」と同じ設定）:

```bash
python -m tranosuke transcribe input.wav --model-name large-v3 --beam-size 10
```

処理内容:

- pyannoteで話者区間を検出（話者区間が重ならない `exclusive_speaker_diarization` を使用）
- 同一話者の短い隙間を結合
- 無音区間検出でIPU候補を分割・微調整
- `--min-ipu-ms` 未満の区間を捨てる
- Whisper または Ruby-ASR にバッファつき音声を渡して書き起こし
- 書き起こしを正規化（下記）
- `IPU.csv` を出力

重なり発話では Whisper は大きい方の声しか書き起こせないため、話者区間は重ならないものを使います。  
`--single-speaker` を付けると、pyannote が別話者として切り出した区間もすべて同じ話者（`A`）として扱います。話者を置き換えた結果、区間の間隔が `--pause-threshold-ms` 以内になったものはつなげます。話者が1人だけの音声で、pyannote が同じ人を複数の話者に分けてしまう場合に使います（話者分離自体は実行するので、処理時間は短くなりません）。  
`--normalize-volume` を付けると、変換後の作業用 wav（`*_mono.wav`、ノイズ低減をした場合はその出力）の音量をそろえて上書きします。発話部分（20 ミリ秒ごとの音量が最大から 40 dB 以内のフレーム）の RMS が -20 dBFS になるように持ち上げ、ピークが 0.99 を超える場合はそこで止めます。話者分離・書き起こし・アラインメントはすべて音量をそろえた音声を使い、保存される wav もその音声です（入力ファイル自体は変更しません）。録音レベルの小さい音声で、Whisper の聞き取りを安定させるために使います。  
書き起こし時のバッファは書き起こしモデルに渡す音声だけに使います。出力されるIPU時刻は無音検出後の区間です。

#### Ruby-ASR について

- [qwen-asr](https://github.com/QwenLM/Qwen3-ASR) の transformers 版で動かします。IPU を長さ順に 32 個ずつまとめて渡すので、1 IPU ずつ渡す Whisper よりずっと速く終わります
- 初めて使うときに、選んだ方のモデル（約 4GB）を Hugging Face から自動ダウンロードします
- GPU では bfloat16 で動かし、VRAM は 9GB 前後使います。Apple Silicon の MPS では float16 で動かします。CPU でも動きますが遅くなります
- Ruby-ASR は漢字の後ろに `漢字[かな]` の形でふりがなを付けることがあるので、`[...]` は外します
- `--beam-size` は使いません

千葉3人会話コーパスの 12 会話（5642 IPU、約 2.2 時間）で、eaf の単語アラインメントから作った IPU を正解にして文字誤り率（CER）を測った結果です。

| モデル | CER |
| --- | --- |
| Ruby-ASR-1.7B `subtitle` | 18.9% |
| Ruby-ASR-1.7B `verbatim` | 19.1% |
| Qwen3-ASR-1.7B（追加学習なし） | 19.6% |

Whisper large-v3（ビーム幅 10）は時間がかかるため、このうち 4 会話だけで測りました。同じ 4 会話では Whisper large-v3 が 28.1%、Qwen3-ASR-1.7B が 22.0% でした。

書き起こしの正規化では、形態素解析と音素アラインメントで扱えるように次の変換をします。

- 算用数字を漢数字にする（`50` → `五十`、`1,000` → `千`、`3.5` → `三点五`、`007` → `〇〇七`）
- 数字と組になる記号を読みにする（`¥500` → `五百円`、`10:30` → `十時三十分`、`2:1` → `二対一`、`3〜5` → `三から五`、`5km` → `五キロメートル`、`30℃` → `三十度`）
- 読み上げられる記号をカタカナにする（`%` → `パーセント`、`@` → `アットマーク`、`&` → `アンド`、`+` → `プラス`、`=` → `イコール` など）
- 仮名の後の波線は引き延ばしとして `ー` にし、それ以外の波線は `から` にする
- 伸ばし棒 `ー` 以外の記号・句読点・空白・文字化けを削除し、先頭の `ー` も削除する

主なオプション:

```bash
--pause-threshold-ms 200
--segment-buffer 0.1
--min-ipu-ms 100
--single-speaker
--normalize-volume
--device cuda
--device-index 0
```

### 4. 書き起こしの正規化

```bash
python -m tranosuke normalize /path/to/IPU.csv
```

既存の `IPU.csv` に、書き起こし時と同じ正規化をかけます。正規化後に空になった IPU と、`--min-ipu-ms`（既定 100）未満の IPU は除きます。`IPUID` は変えません。  
`--output-csv` を指定しない場合は入力ファイルを上書きします。古いバージョンで作った `IPU.csv` から形態素解析・アラインメントをやり直す前に使います。

### 5. 形態素解析

```bash
python -m tranosuke morph /path/to/IPU.csv
```

`IPU.csv` を読み、`morpheme.csv` を出力します。出力列でも `IPUID` を使います。

- 単独の伸ばし棒（`好きで` + `ー`）は直前の形態素に連結し、表層形 `orth` と発音形 `pron` に `ー` を付けます（`でー` / `デー`）。原形 `lemma` と語彙素読み `ruby` は変えません。
- `phonemes` は発音形から作る pydomino 用の音素列です。長音は同じ母音を重ね（`デー` → `d e e`）、撥音は `N`、促音は `cl` です。
- 漢字・仮名以外の文字など、音素が作れない形態素の `phonemes` は空欄になります。

### 6. 音素・単語アラインメント

```bash
python -m tranosuke align /path/to/audio.wav /path/to/IPU.csv /path/to/morpheme.csv
```

出力:

- `IPU.csv`
- `morpheme.csv` は入力側で作成済み
- `phoneme.csv`
- `word.csv`
- `word2IPU.csv`
- `phoneme2IPU.csv`

アラインメントの流れ:

1. 各 IPU の音声に前後 0.1 秒の余白を付けて pydomino に渡します。失敗したら余白を 0.2 秒、0.4 秒、隣の IPU までの空き（最大 1 秒）と広げて再試行します。pydomino は1つのプロセスで使い回し、落ちたときだけ起動し直します。
2. 次の IPU は pydomino を使わず、IPU 区間を音素数で等分します（均等割り当て）。
   - 再試行してもアラインメントできなかった IPU
   - 漢字・ひらがな・カタカナ以外の文字を含む IPU
   - 音素が作れない形態素を含む IPU（その形態素には仮の音素 `unk` を1つ割り当てます）
3. 均等割り当てでも1音素 1 ミリ秒を確保できないほど短い IPU はスキップし、その IPU の音素と語は出力しません。
4. 各 IPU の最初の音素の開始と最後の音素の終了を IPU 境界に合わせます。余白にはみ出した音素は、順番を保ったまま IPU の内側へ詰め、どの音素も最低 1 ミリ秒の長さを残します。語も同じように調整します。
5. 語の区間は、その語の音素の区間から作ります。

IPU 区間そのものは修正しません。`phoneme.csv` と `word.csv` の `aligned` 列は、pydomino でアラインメントできたものが `True`、均等割り当てのものが `False` です。語は、構成する音素がすべて `True` のときだけ `True` です。

pydomino の `min_aligned_timeframe`（pau 以外の各音素に割り当てる最低フレーム数、1 フレーム 10 ミリ秒）は 1 にしています。

### 7. コーパスを一括作成

```bash
python -m tranosuke corpus input.mp4
```

GPU0を使う場合:

```bash
python -m tranosuke corpus input.mp4 --device cuda --device-index 0
```

ノイズ低減も含める場合:

```bash
python -m tranosuke corpus input.mp4 --denoise
```

`transcribe` と同じく `--pause-threshold-ms`、`--segment-buffer`、`--min-ipu-ms`、`--single-speaker`、`--normalize-volume` も指定できます。

### 8. ELAN・Praat・会話分析の書式に書き出す

コーパス作成と IPU 書き起こしでは自動で書き出します。CSV を直したあとに作り直す場合など:

```bash
python -m tranosuke export output_dir --formats eaf textgrid ca
```

### 9. キュー（順番に自動で処理）

`transcribe` / `corpus` と同じ引数で登録し、`queue run` で順番に処理します。

```bash
python -m tranosuke queue add corpus talk1.mp4 --device cuda
python -m tranosuke queue add corpus speakerA.wav speakerB.wav --recording files
python -m tranosuke queue list      # 一覧と状態
python -m tranosuke queue run       # 待ちのジョブを順に処理（なくなったら終わる。--wait で待ち続ける）
python -m tranosuke queue retry <ID>   # 失敗・中断したジョブを待ちに戻す
python -m tranosuke queue remove <ID>
python -m tranosuke queue clear     # 終わったジョブを片付ける
```

### 10. LUUを作成する古いCLI

LUU作成コードは残しています。必要な場合だけCLIから個別に実行できます。

```bash
python -m tranosuke luu /path/to/word.csv
```

通常のGUIと `corpus` コマンドでは `luu.csv` / `word2luu.csv` は出力しません。

## Python API の使い方

### wav変換

```python
from tranosuke import convert_media_to_wavs

result = convert_media_to_wavs("input.mp4")
print(result.mixed_mono_wav)
print(result.channel_wavs)
```

### ノイズ低減

```python
from tranosuke import denoise_media, denoise_wav

output_path = denoise_media("input.wav")
print(output_path)

wav_only_output = denoise_wav("input.wav")
print(wav_only_output)
```

### 一括コーパス作成

```python
from tranosuke import build_corpus

result = build_corpus("input.mp4", use_denoise=True, device="cuda", device_index=0)
print(result.ipu_csv)
print(result.morpheme_csv)
print(result.word_csv)
print(result.word2ipu_csv)
print(result.phoneme2ipu_csv)
print(result.phoneme_csv)
```

## 出力ファイル

通常のコーパス作成では主に次のファイルを生成します。

- `*_mono.wav`
- `*_ch1.wav`, `*_ch2.wav`, ...
- `IPU.csv`
- `recording.json`（録音の種類をどう扱ったか）
- `*_clean.wav`, `*_bleed_log.json`（1人1マイクで回り込みを取り除いたとき）
- `morpheme.csv`
- `word.csv`
- `word2IPU.csv`
- `phoneme.csv`
- `phoneme2IPU.csv`
- `mora.csv`
- `mora2IPU.csv`
- `<名前>.eaf`（ELAN）、`<名前>.TextGrid`（Praat）: 話者ごとに IPU・単語・モーラ・音素の層。区間の間は空の区間で埋めます
- `stats_speakers.csv`, `stats_summary.csv`: 基礎統計量（下記）
- `<名前>_ca.txt`: 会話分析の書式（簡易版）。発話を時刻順に番号付きで並べ、0.2 秒以上の間を `(0.6)` のように、ほかの人と重なって始まった発話を行頭の `[` で示します（IPU 単位なので、重なりの位置は発話の始まりだけです）

### CSV列

`IPU.csv`:

```text
filename,speaker,tier,IPUID,startTime,endTime,IPU
```

`morpheme.csv`:

```text
filename,speaker,IPUID,orth,pos,pos1,pos2,pos3,cForm,cType,lemma,ruby,pron,phonemes,nth,len
```

`word.csv`:

```text
filename,speaker,tier,wordID,startTime,endTime,orth,pos,pos1,pos2,pos3,cForm,cType,lemma,ruby,pron,phonemes,aligned
```

`word2IPU.csv`:

```text
filename,wordID,IPUID,nth,len
```

`phoneme.csv`:

```text
filename,speaker,tier,phonemeID,startTime,endTime,phoneme,aligned
```

`phoneme2IPU.csv`:

```text
filename,phonemeID,IPUID,nth,len
```

`mora.csv`（音素のアラインメントからモーラごとにまとめたもの。`mora` は音素をつなげた表記、`kana` はカタカナ、`phonemes` は構成する音素）:

```text
filename,speaker,tier,moraID,startTime,endTime,mora,kana,phonemes,aligned
```

`mora2IPU.csv`:

```text
filename,moraID,IPUID,nth,len
```

### 基礎統計量

コーパス作成と書き出しで作ります（`python -m tranosuke export output_dir --formats stats` でも作れます）。発話時間は IPU の区間から数えるので、IPU の切り方（無音分割閾値など）で値が変わります。

`stats_speakers.csv`（話者ごと）:

| 列 | 意味 |
| --- | --- |
| `speaker` | 話者 |
| `n_ipus` | IPU の数 |
| `speech_s` | 発話時間の合計（秒） |
| `speech_ratio` | 音声全体に対する発話時間の割合 |
| `mean_ipu_s` | IPU の長さの平均（秒） |
| `median_ipu_s` | IPU の長さの中央値（秒） |
| `max_ipu_s` | IPU の長さの最大（秒） |
| `n_chars` | 書き起こしの文字数 |
| `n_moras` | モーラ数（mora.csv があるとき） |
| `moras_per_s` | 発話速度（モーラ数 ÷ 発話時間、モーラ/秒） |

`stats_summary.csv`（会話全体）:

| 列 | 意味 |
| --- | --- |
| `duration_s` | 音声の長さ（秒） |
| `n_speakers` | 話者数 |
| `n_ipus` | IPU の数 |
| `voiced_s` | 誰かが話している時間（秒） |
| `silence_s` | 誰も話していない時間（秒） |
| `overlap_s` | 2 人以上が同時に話している時間（秒） |
| `overlap_ratio` | 誰かが話している時間に対する、重なりの割合 |

### ID の形式

`IPUID`・`wordID`・`phonemeID` は「開始時刻 + 話者」です（例: `0084830A` = 84.830 秒に始まる話者 A）。  
開始時刻は「秒の整数部 + ミリ秒3桁」で、整数部の桁数は音声ファイルの長さから決めます（最低3桁）。1000 秒未満の音声なら `084830A`、1000 秒以上 10000 秒未満なら `0084830A` のように、同じファイルの中では桁数がそろいます。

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

## 注意点

- Hugging Faceトークンが未設定だと話者分離は実行できません
- 長い音声や話者数が多い音声は時間がかかります
- ノイズ低減はDeepFilterNetの公式バイナリに依存します
- GPUを指定しても環境上使えない場合はCPUへフォールバックすることがあります
- 精度は音質、雑音、重なり発話に大きく左右されます
- Whisper は無音や雑音から「ご視聴ありがとうございました」などの定型文や、同じ語の繰り返しを出力することがあります。とらのすけではこれを判定・除外しません
- 書き起こしの正規化による読みは推測です。単位の読み方（`km` を「キロ」と言うか「キロメートル」と言うか）など、実際の発話と違うことがあります
- 中国語の漢字は日本語の漢字と区別できないため、日本語の読みで推測されます

## 謝辞

とらのすけは、以下のライブラリ、モデル、ツール、データ資源に支えられています。

- [pyannote.audio](https://github.com/pyannote/pyannote-audio) / [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1): 話者分離
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): Whisper書き起こし
- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) / [Ruby-ASR-1.7B](https://huggingface.co/hshispeech/Ruby-ASR-1.7B): Ruby-ASR 書き起こし
- [pydomino](https://github.com/DwangoMediaVillage/pydomino): 音素アラインメント
- [MeCab](https://taku910.github.io/mecab/) / [mecab-python3](https://github.com/SamuraiT/mecab-python3): 形態素解析
- [UniDic-CSJ](https://clrd.ninjal.ac.jp/unidic/): 日本語形態素解析辞書
- [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet): ノイズ低減
- [MaAI](https://github.com/MaAI-Kyoto/MaAI): 回り込みの除去（コードを取り込んでいます。[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）
- [FFmpeg](https://ffmpeg.org/): メディア変換
- [PyTorch](https://pytorch.org/) / [torchaudio](https://pytorch.org/audio/stable/index.html): 音声処理とGPU実行基盤
- [librosa](https://librosa.org/), [soundfile](https://python-soundfile.readthedocs.io/), [NumPy](https://numpy.org/), [pandas](https://pandas.pydata.org/): 音声・表形式データ処理
- [Streamlit](https://streamlit.io/): GUI

これらの開発・公開に関わるすべての方々に感謝します。

## ライセンス

とらのすけのソースコードは [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0) で公開しています（全文は [LICENSE.md](LICENSE.md)）。

- 非商用の目的であれば、使う・改変する・再配布する・改変したものを公開することができます。個人の研究や学習、大学・公的研究機関・非営利団体での利用は、資金の出どころにかかわらず認められます。
- 商用の目的で使うことはできません。
- 配布するときは、受け取る人にライセンスの全文（または上の URL）と、LICENSE.md の先頭にある `Required Notice:` の行を渡してください。

とらのすけが実行時に使うライブラリ・モデル・辞書は、それぞれのライセンスに従います（上の「謝辞」を参照）。たとえば、話者分離のモデル pyannote/speaker-diarization-community-1 は CC BY 4.0、Ruby-ASR-1.7B と Qwen3-ASR は Apache-2.0 です。論文などで使う場合は、各プロジェクトが求める文献も引用してください。
