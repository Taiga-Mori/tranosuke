"""自分のモデル（tranosuke.yaml を置いたフォルダ）を、短い音声で試す。

音声を一定の長さに区切って書き起こし、モデルの生の出力と後処理後の文を並べる。後処理の書き方を確かめるためのもの。
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from tranosuke.transcription import (
    LEFTOVER_TAG_PATTERN,
    QWEN_ASR_LANGUAGES,
    CustomAsrModel,
    _load_qwen_asr_model,
    _prepare_runtime_device,
    _resolve_whisper_device,
    load_custom_asr_model,
    whisper_initial_prompt,
)

CHECK_SAMPLE_RATE = 16000
DEFAULT_CHUNK_SECONDS = 10.0
DEFAULT_MAX_SECONDS = 60.0


@dataclass
class CheckResult:
    source: str
    start: float
    end: float
    raw: str
    cleaned: str

    @property
    def has_leftover(self) -> bool:
        return bool(LEFTOVER_TAG_PATTERN.search(self.cleaned))


def _chunks(path: Path, chunk_seconds: float, max_seconds: float) -> list[tuple[float, float, np.ndarray]]:
    audio, sample_rate = sf.read(str(path), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if sample_rate != CHECK_SAMPLE_RATE:
        divisor = np.gcd(int(sample_rate), CHECK_SAMPLE_RATE)
        audio = resample_poly(audio, CHECK_SAMPLE_RATE // divisor, int(sample_rate) // divisor).astype(np.float32)
    audio = audio[: int(max_seconds * CHECK_SAMPLE_RATE)]
    step = int(chunk_seconds * CHECK_SAMPLE_RATE)
    return [
        (start / CHECK_SAMPLE_RATE, min(start + step, len(audio)) / CHECK_SAMPLE_RATE, audio[start : start + step])
        for start in range(0, len(audio), step)
        if len(audio[start : start + step]) >= CHECK_SAMPLE_RATE // 10
    ]


def _transcribe_raw(model: CustomAsrModel, chunks: list[np.ndarray], device: str | None, device_index: int | None, language: str) -> list[str]:
    """後処理をかける前の、モデルの生の出力。"""
    runtime_device, device_index = _prepare_runtime_device(device, device_index)
    language = model.language or language
    if model.backend == "qwen3-asr":
        asr = _load_qwen_asr_model(model.name, runtime_device, device_index, model)
        results = asr.transcribe(audio=[(chunk, CHECK_SAMPLE_RATE) for chunk in chunks], language=QWEN_ASR_LANGUAGES.get(language, language))
        return [result.text for result in results]
    from faster_whisper import WhisperModel

    whisper_device = _resolve_whisper_device(runtime_device)
    kwargs = {"device": whisper_device}
    if whisper_device == "cuda" and device_index is not None:
        kwargs["device_index"] = device_index
    whisper = WhisperModel(str(model.path), **kwargs)
    texts = []
    for chunk in chunks:
        segments, _ = whisper.transcribe(
            chunk, beam_size=model.beam_size, language=language, initial_prompt=whisper_initial_prompt()
        )
        texts.append("".join(segment.text.strip() for segment in segments if segment.text).strip())
    return texts


def check_custom_model(
    folder: str | Path,
    audio_paths: list[str | Path] | None = None,
    device: str | None = None,
    device_index: int | None = None,
    chunk_seconds: float = DEFAULT_CHUNK_SECONDS,
    max_seconds: float = DEFAULT_MAX_SECONDS,
    language: str = "ja",
) -> tuple[CustomAsrModel, list[CheckResult]]:
    """モデルを読み込み、音声の先頭 max_seconds 秒を chunk_seconds 秒ずつ書き起こす。

    audio_paths を省くと、とらのすけ付属の sample/sample.wav を使う。
    """
    model = load_custom_asr_model(folder)
    if not audio_paths:
        audio_paths = [Path(__file__).resolve().parent.parent / "sample" / "sample.wav"]
    pieces = []
    for path in audio_paths:
        path = Path(path).expanduser().resolve()
        pieces += [(str(path), start, end, audio) for start, end, audio in _chunks(path, chunk_seconds, max_seconds)]
    if not pieces:
        return model, []
    raw = _transcribe_raw(model, [audio for _, _, _, audio in pieces], device, device_index, language)
    results = [
        CheckResult(source=source, start=start, end=end, raw=text, cleaned=model.clean(text))
        for (source, start, end, _), text in zip(pieces, raw)
    ]
    return model, results
