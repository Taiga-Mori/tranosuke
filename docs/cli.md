# コマンドラインから処理する

[README に戻る](../README.md)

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

### 2. ノイズを除去

```bash
python -m tranosuke denoise input.wav
python -m tranosuke denoise input.wav --method afftdn2      # 方法を選ぶ
python -m tranosuke denoise input.wav --device cpu          # 計算機を選ぶ
```

空調・換気扇・サーという音・電源のハムなど、ずっと同じように鳴っている音（定常ノイズ）を小さくします。
使える計算機に合わせて、方法を自動で選びます。

| 方法 | 使うとき | 中身 | 速さ（CPU 4 スレッド） |
|---|---|---|---|
| `mossformergan` | GPU（CUDA）か MPS があるとき | MossFormerGAN_SE_16K に上限 12dB を付けたもの（強調した音に元の音を 10^(-12/20) 倍して足し戻す） | 実時間比 4.4（GPU では 0.13） |
| `afftdn2` | CPU だけのとき | ffmpeg の `highpass=f=60:poles=2` を 2 回 ＋ `afftdn=nr=12:nf=-30:tn=1` | 実時間比 0.03 |

出力は 16kHz モノラルの wav（`denoise_<手法>_<元の名前>.wav`。手法は `mfg`＝MossFormerGAN、`af2`＝afftdn2）です。動画やmp3などを渡した場合は、まず16kHzモノラルwavに変換します。  
MossFormerGAN を初めて使うときだけ、重み（Apache-2.0、38MB）を Hugging Face から自動ダウンロードします。

`afftdn2` は、ffmpeg の版によって出力が遅れます（9.1 では 25ms）。処理のたびにインパルスで遅れを測って戻すので、時刻はずれません。

**書き起こしの前に既定ではかけません。** 2026-12 の比較（Chiba3Party・CEJC の実録音）では、ノイズ除去をかけても書き起こしは
良くなりませんでした（MossFormerGAN 上限 12dB は「前処理なしと区別できない」、afftdn2 は条件によって 1〜2 ポイント悪化）。
F0 や句末の音調を見たいとき、雑音が大きすぎて発話が見つからないときに使ってください。

### 2-2. 回り込みを取り除く

```bash
python -m tranosuke bleed talk_A.wav talk_B.wav talk_C.wav
```

1 人 1 マイク（ピンマイクなど）で同時に録った 2 本以上の wav から、ほかの人の声が自分のマイクに入った分を取り除き、
`debleed_<元の名前>.wav`（16kHz）を書きます。処理の記録は `debleed_<最初の名前>.json` に残ります。
ノイズ除去といっしょに使うときは、**回り込み除去を先**にかけてください（順に使うコーパス作成・書き起こしでは自動でそうなります）。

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

MPS で動くのは話者分離（DiariZen）と Ruby-ASR です。Whisper（faster-whisper）は MPS に対応していないため、MPS を選んでも CPU で動きます。音素アラインメントは常に CPU です。ノイズ除去は GPU・MPS があればそれを使い、なければ ffmpeg（CPU）になります。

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

- DiariZen で話者区間を検出（重なりもそのまま残す）
- 同一話者の短い隙間を結合（別の話者とは重なったままにする）
- 無音区間検出でIPU候補を分割・微調整
- `--min-ipu-ms` 未満の区間を捨てる
- ほかの人の発話にすっぽり入る区間は書き起こさず、中身を空・確からしさ 0 にする
- 残りを Whisper または Ruby-ASR にバッファつき音声を渡して書き起こし
- 書き起こしを正規化（下記）
- `IPU.csv` を出力

発話の重なりはそのまま残します。ただし、ほかの人の発話にすっぽり入ってしまう区間（相手が話している最中のあいづちなど）は、
その音から文字を取り出せないため書き起こしません。区間だけを残し、`IPU` を空、`confidence` を 0 にするので、
画面の「書き起こしを直す」で確からしさの低い順に並べると先頭に来ます。頭や末尾が少し重なるだけの発話は書き起こします。  
`--single-speaker` を付けると、pyannote が別話者として切り出した区間もすべて同じ話者（`A`）として扱います。話者を置き換えた結果、区間の間隔が `--pause-threshold-ms` 以内になったものはつなげます。話者が1人だけの音声で、pyannote が同じ人を複数の話者に分けてしまう場合に使います（話者分離自体は実行するので、処理時間は短くなりません）。  
`--normalize-volume` を付けると、変換後の作業用 wav（`*_mono.wav`、ノイズ除去をした場合はその出力）の音量をそろえて上書きします。発話部分（20 ミリ秒ごとの音量が最大から 40 dB 以内のフレーム）の RMS が -20 dBFS になるように持ち上げ、ピークが 0.99 を超える場合はそこで止めます。話者分離・書き起こし・アラインメントはすべて音量をそろえた音声を使い、保存される wav もその音声です（入力ファイル自体は変更しません）。録音レベルの小さい音声で、Whisper の聞き取りを安定させるために使います。  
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

ノイズ除去も含める場合（回り込み除去のあとにかかります）:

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
