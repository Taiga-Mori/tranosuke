from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.export import EXPORT_FORMATS, export_annotations
from tranosuke.morphology import analyze_ipus
from tranosuke.recording import PreparedRecording, prepare_recording
from tranosuke.transcription import DEFAULT_MIN_IPU_MS, DEFAULT_MODEL_NAME, transcribe_recording


ProgressCallback = Callable[[float, str], None]
# CSV を選ばなかったときに CSV を移す場所（出力フォルダの中の隠しフォルダ）。直したり書き出し直したりするときに使う
HIDDEN_CSV_DIR = ".tranosuke"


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
    export_formats: list[str] | tuple[str, ...] | None = None,
    keep_csv: bool = True,
) -> CorpusBuildResult:
    """
    Run the end-to-end corpus pipeline from media input to CSV outputs.

    input_path は 1 つのファイル、または話者ごとのファイルのリスト。recording_mode は録り方
    （tranosuke.recording.RECORDING_MODES）。1 人 1 マイクなら、回り込みを取り除き（remove_bleed）、
    話者ごとに書き起こして、話者ごとの音声でアラインメントする。ノイズ除去は回り込みの除去のあとに行う。
    export_formats は書き出す形式（tranosuke.export.EXPORT_FORMATS のキー。None ならすべて）。
    keep_csv=False のときは、書き出しのあとで CSV を出力フォルダの中の隠しフォルダ（.tranosuke/）に移す。
    """
    def prepare_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, 0.15 * value, message)

    recording = prepare_recording(
        input_path,
        mode=recording_mode,
        output_dir=output_dir,
        remove_bleed=remove_bleed,
        denoise=use_denoise,
        denoise_device=device or "auto",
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
    exported = export_annotations(target_dir, formats=tuple(EXPORT_FORMATS) if export_formats is None else tuple(export_formats))
    csv_dir = target_dir
    if not keep_csv:
        csv_dir = _hide_csv(target_dir, exclude=set(exported.values()))
    _report_progress(progress_callback, 1.0, "コーパス作成が完了しました")

    return CorpusBuildResult(
        recording=recording,
        working_wav=Path(working_wav),
        ipu_csv=csv_dir / Path(alignment_result["ipu_csv"]).name,
        morpheme_csv=csv_dir / morpheme_csv.name,
        word_csv=csv_dir / Path(alignment_result["word_csv"]).name,
        word2ipu_csv=csv_dir / Path(alignment_result["word2ipu_csv"]).name,
        phoneme2ipu_csv=csv_dir / Path(alignment_result["phoneme2ipu_csv"]).name,
        phoneme_csv=csv_dir / Path(alignment_result["phoneme_csv"]).name,
        mora_csv=csv_dir / Path(alignment_result["mora_csv"]).name,
        mora2ipu_csv=csv_dir / Path(alignment_result["mora2ipu_csv"]).name,
        exported=exported,
    )


def restore_csv(target_dir: Path) -> bool:
    """隠しフォルダ（.tranosuke/）に移した CSV を出力フォルダに戻す。戻したら True。

    書き起こしを直すときは、IPU.csv と解析結果が出力フォルダの直下に揃っている必要がある。
    """
    hidden = target_dir / HIDDEN_CSV_DIR
    if not hidden.is_dir():
        return False
    moved = False
    for path in sorted(hidden.glob("*.csv")):
        path.replace(target_dir / path.name)
        moved = True
    return moved


def _hide_csv(target_dir: Path, exclude: set[Path]) -> Path:
    """出力フォルダの CSV（書き出した基礎統計量などは除く）を隠しフォルダに移す。移した先を返す。"""
    hidden = target_dir / HIDDEN_CSV_DIR
    hidden.mkdir(exist_ok=True)
    keep = {Path(path).resolve() for path in exclude}
    for path in target_dir.glob("*.csv"):
        if path.resolve() not in keep:
            path.replace(hidden / path.name)
    return hidden
