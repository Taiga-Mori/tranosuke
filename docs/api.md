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
