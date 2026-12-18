import argparse
from pathlib import Path
import sys

import pandas as pd

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.config import initialize_app, save_huggingface_token
from tranosuke.corpus import build_corpus
from tranosuke.bleed import remove_bleed
from tranosuke.denoise import METHODS as DENOISE_METHODS
from tranosuke.denoise import denoise_media
from tranosuke.luu import build_luus_from_word_csv
from tranosuke.media import convert_media_to_wavs
from tranosuke.morphology import analyze_ipu_csv
from tranosuke.export import EXPORT_FORMATS, export_annotations
from tranosuke.job_queue import (
    JOB_STATUSES,
    JOB_TASKS,
    add_job,
    clear_finished,
    list_jobs,
    remove_job,
    retry_job,
    run_queue,
    worker_pid,
)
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
CONTEXT_HELP = "書き起こしの手がかりにする文脈（話題、人名・地名・専門用語など）。例: \"歯磨きの話。フッ素、歯間ブラシ\""

MODEL_NAME_HELP = (
    "Whisper のモデル名（turbo, large-v3 など）、または "
    + " / ".join(QWEN_ASR_MODELS)
    + "（Ruby-ASR。--beam-size は使わない）、または自分のモデルの名前（tranosuke models で一覧）。既定は "
    + DEFAULT_MODEL_NAME
)


def _add_pipeline_arguments(parser: argparse.ArgumentParser, corpus: bool = False) -> None:
    """IPU書き起こし・コーパス作成・キューへの登録で共通の引数。"""
    parser.add_argument("input_path", nargs="+", help=INPUT_HELP)
    parser.add_argument("--recording", choices=list(RECORDING_MODES), default="auto", help=RECORDING_HELP)
    parser.add_argument("--no-bleed-removal", action="store_true", help=BLEED_HELP)
    parser.add_argument("--output-dir")
    parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME, help=MODEL_NAME_HELP)
    parser.add_argument("--beam-size", type=int, default=None, help="Whisper のビーム幅（既定 5。自分のモデルは tranosuke.yaml の beam_size）")
    parser.add_argument("--pause-threshold-ms", type=int, default=200)
    parser.add_argument("--segment-buffer", type=float, default=0.1)
    parser.add_argument("--min-ipu-ms", type=int, default=DEFAULT_MIN_IPU_MS)
    parser.add_argument("--single-speaker", action="store_true")
    parser.add_argument("--num-speakers", type=int, default=None, help="話者の人数（わかっていれば指定すると話者分離が正しくなりやすい）")
    parser.add_argument("--normalize-volume", action="store_true")
    parser.add_argument("--device", choices=["cpu", "cuda", "mps"], default=None)
    parser.add_argument("--device-index", type=int, default=None)
    context = parser.add_mutually_exclusive_group()
    context.add_argument("--context", default="", help=CONTEXT_HELP)
    context.add_argument("--context-file", default=None, help="文脈を書いたテキストファイル（--context の代わり）")
    if corpus:
        parser.add_argument("--denoise", action="store_true",
                            help="定常ノイズを小さくする（コーパス作成のみ。回り込み除去のあとにかける）")


def _pipeline_options(args: argparse.Namespace, corpus: bool) -> dict:
    """引数を build_corpus / transcribe_media_to_ipu_csv のキーワード引数にする。"""
    options = dict(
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
        num_speakers=args.num_speakers,
        normalize_volume=args.normalize_volume,
        context=Path(args.context_file).read_text(encoding="utf-8") if args.context_file else args.context,
    )
    if corpus:
        options["use_denoise"] = args.denoise
    return options


def _print_jobs() -> None:
    jobs = list_jobs()
    if not jobs:
        print("ジョブはありません")
    for job in jobs:
        status = JOB_STATUSES.get(job["status"], job["status"])
        progress = f" {int(job['progress'] * 100)}% {job['message']}" if job["status"] == "running" else ""
        error = f"  {job['error']}" if job.get("error") else ""
        print(f"{job['id']}  {status}{progress}  {JOB_TASKS[job['task']]}  {' '.join(job['inputs'])}{error}")
    pid = worker_pid()
    print(f"ワーカー: 動いています（プロセス {pid}）" if pid else "ワーカー: 止まっています", file=sys.stderr)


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

    denoise_parser = subparsers.add_parser("denoise", help="定常ノイズを小さくする")
    denoise_parser.add_argument("input_path")
    denoise_parser.add_argument("--output-dir")
    denoise_parser.add_argument("--device", choices=["cpu", "cuda", "mps"], default=None,
                                help="省略すると、使える計算機から自動で選ぶ")
    denoise_parser.add_argument("--method", choices=sorted(DENOISE_METHODS), default=None,
                                help="省略すると、GPU・MPS があれば mossformergan、なければ afftdn2")

    bleed_parser = subparsers.add_parser("bleed", help="1 人 1 マイクの録音から、ほかの人の声の回り込みを取り除く")
    bleed_parser.add_argument("channel_wavs", nargs="+", help="同時に録った話者ごとの wav（2 本以上）")
    bleed_parser.add_argument("--output-dir")
    bleed_parser.add_argument("--prefix", default="debleed_", help="出力の名前の頭に付ける文字")

    transcribe_parser = subparsers.add_parser("transcribe")
    _add_pipeline_arguments(transcribe_parser)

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
    _add_pipeline_arguments(corpus_parser, corpus=True)

    queue_parser = subparsers.add_parser("queue", help="複数の音声を登録して、順番に自動で処理する（キュー）")
    queue_commands = queue_parser.add_subparsers(dest="queue_command", required=True)
    queue_add = queue_commands.add_parser("add", help="ジョブを登録する（処理は queue run または GUI のキュー画面で始める）")
    queue_add.add_argument("task", choices=list(JOB_TASKS), help="corpus（コーパス作成）か transcribe（IPU書き起こし）")
    _add_pipeline_arguments(queue_add, corpus=True)
    queue_commands.add_parser("list", help="ジョブを一覧する")
    queue_run = queue_commands.add_parser("run", help="待ちのジョブを 1 件ずつ処理する（なくなったら終わる）")
    queue_run.add_argument("--wait", action="store_true", help="待ちのジョブがなくなっても終わらず、新しいジョブを待つ")
    queue_remove = queue_commands.add_parser("remove", help="ジョブを消す（処理中のものは消せない）")
    queue_remove.add_argument("job_ids", nargs="+")
    queue_retry = queue_commands.add_parser("retry", help="失敗・中断したジョブを待ちに戻す")
    queue_retry.add_argument("job_ids", nargs="+")
    queue_commands.add_parser("clear", help="完了・失敗・中断のジョブをまとめて消す")

    anonymize_parser = subparsers.add_parser("anonymize", help="固有名詞の候補を一覧し、選んだ語をテキストと音声で伏せる")
    anonymize_parser.add_argument("output_dir", help="IPU.csv と音声がある作業用フォルダ")
    anonymize_parser.add_argument("--all-words", action="store_true", help="候補の一覧に固有名詞以外も含める")
    anonymize_parser.add_argument("--select", nargs="+", metavar="ID", help="伏せ字にする語の ID")

    export_parser = subparsers.add_parser(
        "export", help="作業用フォルダの結果を ELAN（.eaf）・Praat（.TextGrid）・会話分析の書式に書き出す"
    )
    export_parser.add_argument("output_dir", help="IPU.csv などがあるフォルダ")
    export_parser.add_argument(
        "--formats", nargs="+", choices=list(EXPORT_FORMATS), default=list(EXPORT_FORMATS), help="書き出す形式（既定はすべて）"
    )
    export_parser.add_argument("--audio", default=None, help="ひも付ける音声（省くと recording.json の音声）")

    subparsers.add_parser("models", help="使える書き起こしモデル（自分のモデルを含む）を一覧する")

    check_parser = subparsers.add_parser(
        "check-model", help="自分のモデル（tranosuke.yaml を置いたフォルダ）を短い音声で試し、後処理の前後を並べる"
    )
    check_parser.add_argument("folder", help="tranosuke.yaml を置いたモデルのフォルダ")
    check_parser.add_argument("audio", nargs="*", help="試す音声（省くと sample/sample.wav）")
    check_parser.add_argument("--max-seconds", type=float, default=60.0, help="各音声の先頭から何秒まで使うか（既定 60）")
    check_parser.add_argument("--chunk-seconds", type=float, default=10.0, help="区切る長さ（秒、既定 10）")
    check_parser.add_argument("--device", choices=["cpu", "cuda", "mps"], default=None)
    check_parser.add_argument("--device-index", type=int, default=None)

    # 画面（PANDA・CAMO・EAGLE と同じ作りの、手元で動くサーバ）
    app_parser = subparsers.add_parser("app", help="画面をブラウザで開く")
    app_parser.add_argument("--host", default="127.0.0.1")
    app_parser.add_argument("--port", type=int, default=8770)
    app_parser.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command in {"morph", "align", "luu", "corpus"} or (
        args.command == "queue" and args.queue_command == "run"
    ):
        # キューのワーカーでは、ノイズ除去を使うジョブがそのときに準備する
        initialize_app(include_denoise=args.command == "corpus" and getattr(args, "denoise", False))

    if args.command == "queue":
        if args.queue_command == "add":
            job = add_job(args.task, args.input_path, _pipeline_options(args, corpus=args.task == "corpus"))
            print(job["id"])
        elif args.queue_command == "list":
            _print_jobs()
        elif args.queue_command == "run":
            count = run_queue(stop_when_empty=not args.wait)
            print(f"{count} 件処理しました", file=sys.stderr)
        elif args.queue_command == "remove":
            for job_id in args.job_ids:
                remove_job(job_id)
        elif args.queue_command == "retry":
            for job_id in args.job_ids:
                retry_job(job_id)
        elif args.queue_command == "clear":
            print(f"{clear_finished()} 件消しました")
        return 0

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

    if args.command == "check-model":
        from tranosuke.check_model import check_custom_model

        model, results = check_custom_model(
            args.folder,
            args.audio,
            device=args.device,
            device_index=args.device_index,
            chunk_seconds=args.chunk_seconds,
            max_seconds=args.max_seconds,
        )
        print(f"モデル: {model.name}（{model.label}、{model.backend}、{model.path}）")
        if model.postprocess:
            print("後処理:")
            for number, (kind, pattern, replacement) in enumerate(model.postprocess, start=1):
                extra = f" → {replacement!r}" if kind == "replace" else ""
                print(f"  {number}. {kind} {pattern.pattern!r}{extra}")
        else:
            print("後処理: なし")
        for result in results:
            print(f"--- {Path(result.source).name} {result.start:.1f}〜{result.end:.1f} 秒")
            print(f"  生の出力: {result.raw}")
            print(f"  後処理後: {result.cleaned}")
            if result.has_leftover:
                print("  注意: 後処理のあとに括弧などが残っています（形態素解析ではタグの文字だけが残ります）")
        leftovers = sum(result.has_leftover for result in results)
        print(f"{len(results)} 区間を書き起こしました。括弧などが残った区間: {leftovers}")
        return 1 if leftovers else 0

    if args.command == "anonymize":
        from tranosuke.anonymize import anonymize, review_words

        if args.select:
            print(anonymize(args.output_dir, set(args.select)))
        else:
            for word in review_words(args.output_dir, all_words=args.all_words):
                print(f"{word.key}\t{word.start:.3f}–{word.end:.3f}\t{word.text}")
        return 0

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
        print(denoise_media(args.input_path, output_dir=args.output_dir,
                            device=args.device or "auto", method=args.method))
        return 0

    if args.command == "bleed":
        initialize_app()
        for cleaned in remove_bleed(args.channel_wavs, output_dir=args.output_dir, prefix=args.prefix):
            print(cleaned)
        return 0

    if args.command == "normalize":
        output_csv = Path(args.output_csv) if args.output_csv else Path(args.ipu_csv)
        df_ipu = normalize_ipu_table(pd.read_csv(args.ipu_csv), min_ipu_ms=args.min_ipu_ms)
        df_ipu.to_csv(output_csv, encoding="utf-8_sig", index=False)
        print(output_csv)
        return 0

    if args.command == "transcribe":
        csv_path, _ = transcribe_media_to_ipu_csv(
            _input_paths(args.input_path), progress_callback=_console_progress, **_pipeline_options(args, corpus=False)
        )
        print(csv_path)
        return 0

    if args.command == "morph":
        csv_path, _ = analyze_ipu_csv(args.input_csv, output_csv_path=args.output_csv)
        print(csv_path)
        return 0

    if args.command == "align":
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
            _input_paths(args.input_path), progress_callback=_console_progress, **_pipeline_options(args, corpus=True)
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

    if args.command == "app":
        from tranosuke.web.server import main as app_main

        app_main(["--host", args.host, "--port", str(args.port)] + (["--no-browser"] if args.no_browser else []))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
