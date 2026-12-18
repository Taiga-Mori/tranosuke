# Python API

[README に戻る](../README.md)

## Python API の使い方

### wav変換

```python
from tranosuke import convert_media_to_wavs

result = convert_media_to_wavs("input.mp4")
print(result.mixed_mono_wav)
print(result.channel_wavs)
```

### ノイズ除去

```python
from tranosuke import denoise_media, denoise_wav, select_method

print(select_method())                 # 'mossformergan'（GPU・MPS）か 'afftdn2'（CPU）
print(denoise_media("input.wav"))      # 動画・mp3 なども可。16kHz モノラル wav を書く
print(denoise_wav("input.wav", method="afftdn2", device="cpu"))
```

### 回り込み除去

```python
from tranosuke import remove_bleed

cleaned = remove_bleed(["talk_A.wav", "talk_B.wav"])   # 2 本以上の、同時に録った wav
print(cleaned)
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

### 書き起こしを直して、解析をやり直す

画面の「書き起こしを直す」と同じことを、スクリプトからもできます。

```python
from tranosuke import export_annotations, load_ipus, redo_analysis, save_ipus

table = load_ipus("output/talk")              # IPU.csv を読む（文字ごとの生成トークン確率つき）
table.loc[0, "IPU"] = "そうですよね"
ipu_csv, backup = save_ipus("output/talk", table)   # 元の IPU.csv は日時つきの控えを残す
redo_analysis("output/talk")                  # 直した発話だけ形態素解析とアラインメントをやり直す
export_annotations("output/talk", formats=["eaf", "stats"])
```

`save_ipus` は話者・時刻のおかしい行を見つけると `ValueError` にし、書き起こしは形態素解析で扱える形に直してから保存します（例: 3時 → 三時）。`redo_analysis` は変更・追加した発話だけを解析し直し、削除した発話の解析結果を取り除いて、書き出しと基礎統計量を会話全体で作り直します。
