# サンプル音声

とらのすけの機能をひと通り試せる、3 人の雑談（58 秒）です。とらのすけの紹介をしています。

音声はすべて 16 kHz・16 bit・モノラル（`sample_3ch.wav` だけ 3 チャンネル）。とらのすけはどの機能でも
16 kHz に落としてから処理するので、この周波数で結果は変わりません。

## 入っているもの

### 元の音声

| ファイル | 中身 | 試せること |
| --- | --- | --- |
| `sample.wav` | 3 人を混ぜた 1 チャンネル | 話者分離つきの書き起こし |
| `sample_noise.wav` | 上に雑音を足したもの | ノイズ除去 |
| `sample_3ch.wav` | 1 つのファイルの 3 チャンネルが 1 人ずつ | 1人1マイクの書き起こし |
| `sample_A.wav`・`_B`・`_C` | 話者ごとの wav | 話者ごとのファイルの書き起こし |
| `sample_noise_A.wav`・`_B`・`_C` | 話者ごと（雑音あり） | ノイズ除去 |
| `sample_bleed_A.wav`・`_B`・`_C` | 話者ごと（回り込みあり） | 回り込み除去 |
| `sample_noise_bleed_A.wav`・`_B`・`_C` | 話者ごと（雑音あり・回り込みあり） | 回り込み除去 → ノイズ除去 |
| `sample_video.mp4` | `sample.wav` に波形の映像を付けたもの | 動画からの書き起こし |
| `sample_script.txt` | 台本（時刻つき） | 書き起こしの答え合わせ |

### とらのすけで処理したもの

名前の頭が、何をどの手法でやったかを表します。

- `debleed_` … 回り込みを取り除いた
- `denoise_mfg_` … ノイズを取り除いた（MossFormerGAN。GPU・MPS があるときの既定）
- `denoise_af2_` … ノイズを取り除いた（afftdn2。CPU だけのときの既定）

| ファイル | 何をしたか |
| --- | --- |
| `debleed_sample_bleed_*.wav` | `sample_bleed_*.wav` の回り込みを取り除いた |
| `debleed_sample_noise_bleed_*.wav` | `sample_noise_bleed_*.wav` の回り込みを取り除いた |
| `denoise_mfg_sample_noise.wav`・`denoise_mfg_sample_noise_*.wav` | 雑音を取り除いた |
| `denoise_af2_sample_noise.wav` | 同じものを CPU の手法で取り除いた（聞き比べ用） |
| `denoise_mfg_debleed_sample_noise_bleed_*.wav` | 回り込みを取り除いてから雑音を取り除いた |
| `debleed_*.json` | 回り込み除去の記録（推定した遅れ・減衰） |

## 試し方

```bash
tranosuke corpus sample/sample_3ch.wav --output-dir output        # 1人1マイク
tranosuke corpus sample/sample.wav --output-dir output            # 混ぜた1本（話者分離）
tranosuke bleed sample/sample_bleed_A.wav sample/sample_bleed_B.wav sample/sample_bleed_C.wav
tranosuke denoise sample/sample_noise.wav
```

話者ごとのファイルをまとめて 1 つの会話として扱うときは、話者の順に並べます。

```bash
tranosuke corpus sample/sample_A.wav sample/sample_B.wav sample/sample_C.wav --recording files --output-dir output
```

## 会話の中身

- 15 発話、話者は 3 人（聞き役・説明役・補足役）。
- 発話の重なりが 8 箇所あります。うち 2 つは**あいづちで、相手の発話のど真ん中**に入っています
  （「へえ、便利だね。」4.69〜6.93 秒、「なるほどね。」50.41〜51.65 秒）。
- 1人1マイク（`sample_3ch.wav`）なら、あいづちも別のチャンネルにあるのでそのまま書き起こせます。
  混ぜた 1 本（`sample.wav`）では、相手の発話にすっぽり入る区間は音から文字を取り出せないので、
  とらのすけは**区間だけを残し、中身を空・確からしさ 0**にします。画面の「書き起こしを直す」で
  怪しい順に並べると先頭に来るので、音を聞いて埋められます。

## どうやって作ったか

- **台本**は人が書いたものです（`sample_script.txt`）。
- **声**は [Irodori-TTS](https://github.com/Aratako/Irodori-TTS) v5-Small（コード・重みとも MIT）で合成しました。
  実在の人の声は使っていません。「明るくはきはきした若い女性の声」のような**説明文から声を作る機能**
  （voice caption）で 3 人ぶんの架空の声を作り、話者ごとに「種」の音声を 1 本作って、それを参照に
  各発話を合成しています（発話ごとに声がぶれないため）。合成音声には SilentCipher の電子透かしが入ります。
- **雑音**は計算で作った定常雑音です。空調風の低い唸り（120 Hz の低域通過を 2 回かけたノイズ）、
  サーというヒス、50・100・150 Hz の電源ハムを混ぜています。SN 比は話者ごとに 13〜17 dB。
- **回り込み**も計算で作っています。マイクの間隔を 1.1〜1.6 m として、距離のぶんの遅れ（3.2〜4.7 ms）と
  減衰（−12〜−16 dB）、早い反射 3 つを足しました。

雑音も回り込みも誰かの録音を使っていないので、出どころのライセンスを気にせず配れます。

## 確かめたこと

このサンプルをとらのすけに通した結果です（2026-12-19、GPU あり）。

| 試したこと | 結果 |
| --- | --- |
| 1人1マイク（`sample_3ch.wav`） | 27 IPU。あいづちも書き起こせた。台本との違いは「ねえ→ね」「ELAN→Eラン」「録った→撮った」「書き起こし→吐き起こし」の 4 箇所 |
| 話者分離（`sample.wav`） | 3 人と正しく判定。28 IPU のうち 4 つが、相手の発話に埋もれた区間（中身は空・確からしさ 0） |
| 録り方の自動判定 | `sample_3ch.wav` を「1人1マイク」、`sample.wav` を「1チャンネル」と判定 |
| 回り込み除去 | 推定した遅れは設計どおり（1.1 m → 51.2 サンプル、1.3 m → 60.8、1.6 m → 74.8 @16 kHz）。ほかの人の声が 27〜37 dB 減り、自分の声は 0.4 dB 以内で保たれた |
| ノイズ除去（MossFormerGAN） | 無音区間の雑音が 11〜12 dB 減った。声は正解より 1.5〜2 dB 大きくなる |
| ノイズ除去（afftdn2） | 無音区間の雑音が 7.3 dB 減った。声の大きさは正解とほぼ同じ |
| 回り込み除去 → ノイズ除去 | 自分が話していない区間が 23〜27 dB 減った |

## ライセンス

音声はすべて、MIT ライセンスのモデルで合成したものと、計算で作った雑音・回り込みです。
利用・再配布に追加の条件はありません（とらのすけ本体のライセンスには従ってください）。
