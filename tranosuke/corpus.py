from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.denoise import denoise_media
from tranosuke.media import MediaConversionResult, convert_media_to_wavs, normalize_wav_volume
from tranosuke.morphology import analyze_ipus
from tranosuke.transcription import DEFAULT_MIN_IPU_MS, DEFAULT_MODEL_NAME, transcribe_ipus


ProgressCallback = Callable[[float, str], None]


def _report_progress(progress_callback: ProgressCallback | None, value: float, message: str) -> None:
    if progress_callback is None:
        return
    progress_callback(max(0.0, min(1.0, value)), message)


@dataclass(frozen=True)
class CorpusBuildResult:
    media: MediaConversionResult
    working_wav: Path
    ipu_csv: Path
    morpheme_csv: Path
    word_csv: Path
    word2ipu_csv: Path
    phoneme2ipu_csv: Path
    phoneme_csv: Path


def build_corpus(
    input_path: str | Path,
    output_dir: str | Path | None = None,
    use_denoise: bool = False,
    model_name: str = DEFAULT_MODEL_NAME,
    beam_size: int | None = None,
    pause_threshold_ms: int = 200,
    device: str | None = None,
    device_index: int | None = None,
    segment_buffer_s: float = 0.1,
    progress_callback: ProgressCallback | None = None,
    min_ipu_ms: int = DEFAULT_MIN_IPU_MS,
    single_speaker: bool = False,
    normalize_volume: bool = False,
) -> CorpusBuildResult:
    """
    Run the end-to-end corpus pipeline from media input to CSV outputs.
    """
    _report_progress(progress_callback, 0.0, "wavへ変換しています")
    media_result = convert_media_to_wavs(input_path, output_dir=output_dir, split_channels=True)
    working_wav = media_result.mixed_mono_wav

    if use_denoise:
        _report_progress(progress_callback, 0.08, "ノイズ低減を実行しています")
        working_wav = denoise_media(working_wav)

    if normalize_volume:
        # 保存される作業用 wav そのものを正規化するので、書き起こし・アラインメントとも正規化後の音声を使う
        _report_progress(progress_callback, 0.08, "音量をそろえています")
        normalize_wav_volume(working_wav)

    transcribe_start = 0.15 if use_denoise else 0.08

    def transcribe_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, transcribe_start + (0.62 - transcribe_start) * value, message)

    df_ipu = transcribe_ipus(
        working_wav,
        model_name=model_name,
        beam_size=beam_size,
        pause_threshold_ms=pause_threshold_ms,
        device=device,
        device_index=device_index,
        segment_buffer_s=segment_buffer_s,
        progress_callback=transcribe_progress,
        min_ipu_ms=min_ipu_ms,
        single_speaker=single_speaker,
    )
    _report_progress(progress_callback, 0.68, "形態素解析を実行しています")
    df_morph = analyze_ipus(df_ipu)

    target_dir = media_result.mixed_mono_wav.parent
    morpheme_csv = target_dir / "morpheme.csv"
    df_morph.to_csv(morpheme_csv, encoding="utf-8_sig", index=False)

    _report_progress(progress_callback, 0.76, "音素・単語アラインメントを実行しています")
    alignment_result = align_phonemes_and_words(
        working_wav, df_ipu, df_morph, output_dir=target_dir, alignment_buffer_s=segment_buffer_s
    )
    _report_progress(progress_callback, 1.0, "コーパス作成が完了しました")

    return CorpusBuildResult(
        media=media_result,
        working_wav=Path(working_wav),
        ipu_csv=Path(alignment_result["ipu_csv"]),
        morpheme_csv=morpheme_csv,
        word_csv=Path(alignment_result["word_csv"]),
        word2ipu_csv=Path(alignment_result["word2ipu_csv"]),
        phoneme2ipu_csv=Path(alignment_result["phoneme2ipu_csv"]),
        phoneme_csv=Path(alignment_result["phoneme_csv"]),
    )
