# 出力ファイルと列

[README に戻る](../README.md)

## 出力ファイル

通常のコーパス作成では主に次のファイルを生成します。

- `*_mono.wav`
- `*_ch1.wav`, `*_ch2.wav`, ...
- `IPU.csv`
- `recording.json`（録音の種類をどう扱ったか）
- `debleed_*.wav`, `debleed_*.json`（1人1マイクで回り込みを取り除いたとき）
- `denoise_mfg_*.wav`・`denoise_af2_*.wav`（ノイズを取り除いたとき。`mfg`＝MossFormerGAN、`af2`＝afftdn2）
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
    
### Ruby-ASR の確信度

`IPU.csv` の `confidence` は生成トークンの最低確率（0〜1）です。`char_confidences` は、正規化後の各文字に対応する値の JSON 配列です。対応が取れなかった値は `null` になります。対応しないモデルと手で修正した区間ではスコア欄が空になります。
ほかの人の発話にすっぽり入っていて書き起こせなかった区間は、`IPU` が空・`confidence` が 0 になります（区間は残るので、あとから画面で埋められます）。
