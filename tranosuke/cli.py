import argparse
from pathlib import Path
import sys

import pandas as pd

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.config import initialize_app, save_huggingface_token
from tranosuke.corpus import build_corpus
from tranosuke.denoise import denoise_media
from tranosuke.luu import build_luus_from_word_csv
from tranosuke.media import convert_media_to_wavs
from tranosuke.morphology import analyze_ipu_csv
from tranosuke.export import EXPORT_FORMATS, export_annotations
from tranosuke.recording import RECORDING_MODES
from tranosuke.transcription import (
    DEFAULT_MIN_IPU_MS,
    DEFAULT_MODEL_NAME,
    QWEN_ASR_MODELS,
    find_custom_asr_models,
    normalize_ipu_table,
    transcribe_media_to_ipu_csv,
)


INPUT_HELP = "入力ファイル。話者ごとに別々のファイルなら、話者の順にすべて並べる（--recording files）"
RECORDING_HELP = "録り方: " + " / ".join(f"{key}（{label}）" for key, label in RECORDING_MODES.items()) + "。既定は auto"
BLEED_HELP = "1人1マイクのとき、ほかの人の声の回り込みを取り除かない"

MODEL_NAME_HELP = (
    "Whisper のモデル名（turbo, large-v3 など）、または "
    + " / ".join(QWEN_ASR_MODELS)
    + "（Ruby-ASR。--beam-size は使わない）、または自分のモデルの名前（tranosuke models で一覧）。既定は "
    + DEFAULT_MODEL_NAME
)


def _input_paths(paths: list[str]) -> str | list[str]:
    """入力が 1 つならそのパス、複数なら（話者ごとのファイルとして）リストのまま渡す。"""
    return paths[0] if len(paths) == 1 else paths


def _console_progress(value: float, message: str) -> None:
    width = 32
    filled = int(width * max(0.0, min(1.0, value)))
    bar = "#" * filled + "-" * (width - filled)
    percent = int(max(0.0, min(1.0, value)) * 100)
    sys.stderr.write(f"\r[{bar}] {percent:3d}% {message}")
    sys.stderr.flush()
    if value >= 1.0:
        sys.stderr.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tranosuke")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init")

    token_parser = subparsers.add_parser("token")
    token_parser.add_argument("value")

    convert_parser = subparsers.add_parser("convert")
    convert_parser.add_argument("input_path")
    convert_parser.add_argument("--output-dir")
    convert_parser.add_argument("--no-split-channels", action="store_true")

    denoise_parser = subparsers.add_parser("denoise")
    denoise_parser.add_argument("input_path")
    denoise_parser.add_argument("--output-dir")

    transcribe_parser = subparsers.add_parser("transcribe")
    transcribe_parser.add_argument("input_path", nargs="+", help=INPUT_HELP)
    transcribe_parser.add_argument("--recording", choices=list(RECORDING_MODES), default="auto", help=RECORDING_HELP)
    transcribe_parser.add_argument("--no-bleed-removal", action="store_true", help=BLEED_HELP)
    transcribe_parser.add_argument("--output-dir")
    transcribe_parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME, help=MODEL_NAME_HELP)
    transcribe_parser.add_argument("--beam-size", type=int, default=None, help="Whisper のビーム幅（既定 5。自分のモデルは tranosuke.yaml の beam_size）")
    transcribe_parser.add_argument("--pause-threshold-ms", type=int, default=200)
    transcribe_parser.add_argument("--segment-buffer", type=float, default=0.1)
    transcribe_parser.add_argument("--min-ipu-ms", type=int, default=DEFAULT_MIN_IPU_MS)
    transcribe_parser.add_argument("--single-speaker", action="store_true")
    transcribe_parser.add_argument("--normalize-volume", action="store_true")
    transcribe_parser.add_argument("--device", choices=["cpu", "cuda", "mps"], default=None)
    transcribe_parser.add_argument("--device-index", type=int, default=None)

    normalize_parser = subparsers.add_parser("normalize")
    normalize_parser.add_argument("ipu_csv")
    normalize_parser.add_argument("--output-csv")
    normalize_parser.add_argument("--min-ipu-ms", type=int, default=DEFAULT_MIN_IPU_MS)

    morph_parser = subparsers.add_parser("morph")
    morph_parser.add_argument("input_csv")
    morph_parser.add_argument("--output-csv")

    align_parser = subparsers.add_parser("align")
    align_parser.add_argument("audio_path")
    align_parser.add_argument("ipu_csv")
    align_parser.add_argument("morpheme_csv")
    align_parser.add_argument("--output-dir")
    align_parser.add_argument("--alignment-buffer", type=float, default=0.1)

    luu_parser = subparsers.add_parser("luu")
    luu_parser.add_argument("word_csv")
    luu_parser.add_argument("--output-dir")

    corpus_parser = subparsers.add_parser("corpus")
    corpus_parser.add_argument("input_path", nargs="+", help=INPUT_HELP)
    corpus_parser.add_argument("--recording", choices=list(RECORDING_MODES), default="auto", help=RECORDING_HELP)
    corpus_parser.add_argument("--no-bleed-removal", action="store_true", help=BLEED_HELP)
    corpus_parser.add_argument("--output-dir")
    corpus_parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME, help=MODEL_NAME_HELP)
    corpus_parser.add_argument("--beam-size", type=int, default=None, help="Whisper のビーム幅（既定 5。自分のモデルは tranosuke.yaml の beam_size）")
    corpus_parser.add_argument("--pause-threshold-ms", type=int, default=200)
    corpus_parser.add_argument("--segment-buffer", type=float, default=0.1)
    corpus_parser.add_argument("--min-ipu-ms", type=int, default=DEFAULT_MIN_IPU_MS)
    corpus_parser.add_argument("--single-speaker", action="store_true")
    corpus_parser.add_argument("--normalize-volume", action="store_true")
    corpus_parser.add_argument("--device", choices=["cpu", "cuda", "mps"], default=None)
    corpus_parser.add_argument("--device-index", type=int, default=None)
    corpus_parser.add_argument("--denoise", action="store_true")

    export_parser = subparsers.add_parser(
        "export", help="作業用フォルダの結果を ELAN（.eaf）・Praat（.TextGrid）・会話分析の書式に書き出す"
    )
    export_parser.add_argument("output_dir", help="IPU.csv などがあるフォルダ")
    export_parser.add_argument(
        "--formats", nargs="+", choices=list(EXPORT_FORMATS), default=list(EXPORT_FORMATS), help="書き出す形式（既定はすべて）"
    )
    export_parser.add_argument("--audio", default=None, help="ひも付ける音声（省くと recording.json の音声）")

    subparsers.add_parser("models", help="使える書き起こしモデル（自分のモデルを含む）を一覧する")

    gui_parser = subparsers.add_parser("gui")
    gui_parser.add_argument("--port", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command in {"morph", "align", "luu", "corpus", "gui"}:
        initialize_app(include_denoise=args.command == "corpus" and getattr(args, "denoise", False))

    if args.command == "init":
        paths = initialize_app()
        print(paths.cache_dir)
        return 0

    if args.command == "export":
        for path in export_annotations(args.output_dir, formats=args.formats, audio_path=args.audio).values():
            print(path)
        return 0

    if args.command == "models":
        print("組み込みのモデル:")
        for name in QWEN_ASR_MODELS:
            print(f"  {name}")
        print("  Whisper のモデル名（turbo, large-v3 など）")
        errors: list[str] = []
        custom_models = find_custom_asr_models(errors)
        print("自分のモデル:" if custom_models else "自分のモデル: なし")
        for model in custom_models.values():
            print(f"  {model.name}  {model.label}（{model.backend}、{model.path}）")
        if errors:
            print("読み込めなかった自分のモデル:")
            for error in errors:
                print(f"  {error}")
        return 1 if errors else 0

    if args.command == "token":
        save_huggingface_token(args.value)
        print("saved")
        return 0

    if args.command == "convert":
        result = convert_media_to_wavs(
            args.input_path,
            output_dir=args.output_dir,
            split_channels=not args.no_split_channels,
        )
        print(result.mixed_mono_wav)
        for channel_wav in result.channel_wavs:
            print(channel_wav)
        return 0

    if args.command == "denoise":
        initialize_app(include_denoise=True)
        print(denoise_media(args.input_path, output_dir=args.output_dir))
        return 0

    if args.command == "normalize":
        output_csv = Path(args.output_csv) if args.output_csv else Path(args.ipu_csv)
        df_ipu = normalize_ipu_table(pd.read_csv(args.ipu_csv), min_ipu_ms=args.min_ipu_ms)
        df_ipu.to_csv(output_csv, encoding="utf-8_sig", index=False)
        print(output_csv)
        return 0

    if args.command == "transcribe":
        csv_path, _ = transcribe_media_to_ipu_csv(
            _input_paths(args.input_path),
            recording_mode=args.recording,
            remove_bleed=not args.no_bleed_removal,
            output_dir=args.output_dir,
            model_name=args.model_name,
            beam_size=args.beam_size,
            pause_threshold_ms=args.pause_threshold_ms,
            device=args.device,
            device_index=args.device_index,
            segment_buffer_s=args.segment_buffer,
            min_ipu_ms=args.min_ipu_ms,
            single_speaker=args.single_speaker,
            normalize_volume=args.normalize_volume,
            progress_callback=_console_progress,
        )
        print(csv_path)
        return 0

    if args.command == "morph":
        csv_path, _ = analyze_ipu_csv(args.input_csv, output_csv_path=args.output_csv)
        print(csv_path)
        return 0

    if args.command == "align":
        import pandas as pd

        df_ipu = pd.read_csv(args.ipu_csv)
        # 記号など音素のない形態素は phonemes が空欄なので、NaN ではなく空文字列として読む
        df_morph = pd.read_csv(args.morpheme_csv, keep_default_na=False)
        result = align_phonemes_and_words(
            args.audio_path,
            df_ipu,
            df_morph,
            output_dir=args.output_dir,
            alignment_buffer_s=args.alignment_buffer,
        )
        print(result["phoneme_csv"])
        print(result["word_csv"])
        print(result["word2ipu_csv"])
        print(result["phoneme2ipu_csv"])
        print(result["mora_csv"])
        print(result["mora2ipu_csv"])
        print(result["ipu_csv"])
        return 0

    if args.command == "luu":
        result = build_luus_from_word_csv(args.word_csv, output_dir=args.output_dir)
        print(result["luu_csv"])
        print(result["word2luu_csv"])
        return 0

    if args.command == "corpus":
        result = build_corpus(
            _input_paths(args.input_path),
            recording_mode=args.recording,
            remove_bleed=not args.no_bleed_removal,
            output_dir=args.output_dir,
            use_denoise=args.denoise,
            model_name=args.model_name,
            beam_size=args.beam_size,
            pause_threshold_ms=args.pause_threshold_ms,
            device=args.device,
            device_index=args.device_index,
            segment_buffer_s=args.segment_buffer,
            min_ipu_ms=args.min_ipu_ms,
            single_speaker=args.single_speaker,
            normalize_volume=args.normalize_volume,
            progress_callback=_console_progress,
        )
        if result.recording.layout is not None:
            print(f"録り方の判定: {result.recording.layout.description}", file=sys.stderr)
        print(result.ipu_csv)
        print(result.morpheme_csv)
        print(result.word_csv)
        print(result.word2ipu_csv)
        print(result.phoneme2ipu_csv)
        print(result.phoneme_csv)
        print(result.mora_csv)
        print(result.mora2ipu_csv)
        return 0

    if args.command == "gui":
        import streamlit.web.cli as stcli

        gui_script = str(Path(__file__).with_name("gui.py"))
        sys.argv = ["streamlit", "run", gui_script, "--global.developmentMode=false"]
        if args.port is not None:
            sys.argv.append(f"--server.port={args.port}")
        return stcli.main()

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
