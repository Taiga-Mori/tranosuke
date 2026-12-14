from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.export import export_annotations
from tranosuke.morphology import analyze_ipus
from tranosuke.recording import PreparedRecording, prepare_recording
from tranosuke.transcription import DEFAULT_MIN_IPU_MS, DEFAULT_MODEL_NAME, transcribe_recording


ProgressCallback = Callable[[float, str], None]


def _report_progress(progress_callback: ProgressCallback | None, value: float, message: str) -> None:
    if progress_callback is None:
        return
    progress_callback(max(0.0, min(1.0, value)), message)


@dataclass(frozen=True)
class CorpusBuildResult:
    recording: PreparedRecording
    working_wav: Path
    ipu_csv: Path
    morpheme_csv: Path
    word_csv: Path
    word2ipu_csv: Path
    phoneme2ipu_csv: Path
    phoneme_csv: Path
    mora_csv: Path
    mora2ipu_csv: Path
    exported: dict[str, Path]


def build_corpus(
    input_path: str | Path | list[str | Path],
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
    num_speakers: int | None = None,
    normalize_volume: bool = False,
    recording_mode: str = "auto",
    remove_bleed: bool = True,
    context: str = "",
) -> CorpusBuildResult:
    """
    Run the end-to-end corpus pipeline from media input to CSV outputs.

    input_path は 1 つのファイル、または話者ごとのファイルのリスト。recording_mode は録り方
    （tranosuke.recording.RECORDING_MODES）。1 人 1 マイクなら、回り込みを取り除き（remove_bleed）、
    話者ごとに書き起こして、話者ごとの音声でアラインメントする。ノイズ低減は回り込みの除去のあとに行う。
    """
    def prepare_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, 0.15 * value, message)

    recording = prepare_recording(
        input_path,
        mode=recording_mode,
        output_dir=output_dir,
        remove_bleed=remove_bleed,
        denoise=use_denoise,
        normalize_volume=normalize_volume,
        progress_callback=prepare_progress,
    )
    working_wav = recording.mixed_wav

    def transcribe_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, 0.15 + (0.62 - 0.15) * value, message)

    df_ipu = transcribe_recording(
        recording,
        model_name=model_name,
        beam_size=beam_size,
        pause_threshold_ms=pause_threshold_ms,
        device=device,
        device_index=device_index,
        segment_buffer_s=segment_buffer_s,
        progress_callback=transcribe_progress,
        min_ipu_ms=min_ipu_ms,
        single_speaker=single_speaker,
        num_speakers=num_speakers,
        context=context,
    )
    _report_progress(progress_callback, 0.68, "形態素解析を実行しています")
    df_morph = analyze_ipus(df_ipu)

    target_dir = recording.output_dir
    morpheme_csv = target_dir / "morpheme.csv"
    df_morph.to_csv(morpheme_csv, encoding="utf-8_sig", index=False)

    _report_progress(progress_callback, 0.76, "音素・単語アラインメントを実行しています")
    alignment_result = align_phonemes_and_words(
        recording.alignment_audio(), df_ipu, df_morph, output_dir=target_dir, alignment_buffer_s=segment_buffer_s
    )
    _report_progress(progress_callback, 0.97, "ELAN・Praat・会話分析の書式に書き出しています")
    exported = export_annotations(target_dir)
    _report_progress(progress_callback, 1.0, "コーパス作成が完了しました")

    return CorpusBuildResult(
        recording=recording,
        working_wav=Path(working_wav),
        ipu_csv=Path(alignment_result["ipu_csv"]),
        morpheme_csv=morpheme_csv,
        word_csv=Path(alignment_result["word_csv"]),
        word2ipu_csv=Path(alignment_result["word2ipu_csv"]),
        phoneme2ipu_csv=Path(alignment_result["phoneme2ipu_csv"]),
        phoneme_csv=Path(alignment_result["phoneme_csv"]),
        mora_csv=Path(alignment_result["mora_csv"]),
        mora2ipu_csv=Path(alignment_result["mora2ipu_csv"]),
        exported=exported,
    )
