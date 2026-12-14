import faulthandler
import os
import signal
import sys
import threading
import traceback
from pathlib import Path

import pandas as pd
import streamlit as st

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.config import initialize_app, is_mps_available, list_cuda_devices, read_user_config, save_huggingface_token
from tranosuke.corpus import build_corpus
from tranosuke.denoise import denoise_media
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
    start_worker,
    worker_pid,
)
from tranosuke.recording import RECORDING_MODES, describe_recording_info
from tranosuke.transcription import DEFAULT_MIN_IPU_MS, find_custom_asr_models, transcribe_media_to_ipu_csv


_FAULT_LOG_FILE = None


QUALITY_OPTIONS = {
    "Ruby-ASR 字幕向け（subtitle）": {"model_name": "ruby-subtitle", "beam_size": 5},
    "Ruby-ASR 逐語向け（verbatim）": {"model_name": "ruby-verbatim", "beam_size": 5},
    "Whisper turbo（スピード優先）": {"model_name": "turbo", "beam_size": 5},
    "Whisper large-v3（クオリティ優先）": {"model_name": "large-v3", "beam_size": 10},
}


def _quality_options() -> dict[str, dict]:
    """組み込みのモデルに、自分のモデル（models/ などに tranosuke.yaml を置いたもの）を加える。"""
    options = dict(QUALITY_OPTIONS)
    for model in find_custom_asr_models().values():
        options[f"{model.label}（自分のモデル: {model.name}）"] = {"model_name": model.name, "beam_size": model.beam_size}
    return options


def _recording_inputs(key: str) -> tuple[str | list[str], str, bool]:
    """録り方と入力ファイルを選ぶ。戻り値は (入力, 録り方, 回り込みを取り除くか)。"""
    mode = st.radio(
        "録音の種類",
        list(RECORDING_MODES),
        format_func=RECORDING_MODES.get,
        key=f"{key}_recording_mode",
        help="「自動で判定する」では、複数チャンネルのファイルが1人1マイクか、同じ音の複製か、"
        "同じ場所の複数マイクかを音から判定します。判定と違うときは、正しい種類を選んでください。",
    )
    if mode == "files":
        text = st.text_area(
            "話者ごとのファイル（1行に1つ、話者の順に）",
            key=f"{key}_input_files",
            help="同時に録り始めた、話者ごとのファイルを並べます。話者は上から A、B、C… になります。",
        )
        inputs: str | list[str] = [line.strip().strip('"') for line in text.splitlines() if line.strip()]
    else:
        inputs = st.text_input("入力ファイル", key=f"{key}_input")
    remove_bleed = True
    if mode in ("auto", "channels", "files"):
        remove_bleed = st.checkbox(
            "1人1マイクのとき、ほかの人の声の回り込みを取り除く",
            value=True,
            key=f"{key}_remove_bleed",
            help="ピンマイクなどで、ほかの人の声が自分のマイクに入るのを取り除きます（MaAI の回り込み除去）。",
        )
    return inputs, mode, remove_bleed


def _num_speakers_input(key: str) -> int | None:
    value = st.number_input(
        "話者の人数（わかれば）",
        min_value=0, max_value=20, value=0, step=1, key=f"{key}_num_speakers",
        help="0 のときは自動で推定します。人数がわかっているときは入れると、話者分離が正しくなりやすいです。",
    )
    return int(value) or None


def _context_input(key: str) -> str:
    return st.text_area(
        "文脈（任意）",
        key=f"{key}_context",
        placeholder="例: 歯磨きについての雑談。フッ素、歯間ブラシ、山田先生",
        help="話題や、人名・地名・専門用語などを書いておくと、書き起こしの手がかりになります（Ruby-ASR などの Qwen3-ASR 系と Whisper）。"
        "書いた言葉に引っぱられて、言っていない語が出ることもあるので、短く必要なものだけにしてください。",
    )


def _show_recording_info(output_dir: Path) -> None:
    description = describe_recording_info(output_dir)
    if description:
        st.info(description)


def _quit_button() -> None:
    """とらのすけ（このアプリのサーバ）を終了する。押し間違えないよう、確認してから終了する。"""
    with st.popover("とらのすけを終了"):
        st.write("処理中の作業は止まります。終了しますか？")
        if st.button("終了する", key="quit_confirm", type="primary"):
            st.warning("とらのすけを終了しました。このタブは閉じてかまいません。")
            # 画面に表示を送る時間をおいてから、自分のプロセスを止める
            threading.Timer(1.0, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()


def _custom_model_errors() -> None:
    """tranosuke.yaml の書き間違いなどで読めなかった自分のモデルがあれば知らせる。"""
    errors: list[str] = []
    find_custom_asr_models(errors)
    for error in errors:
        st.warning(f"読み込めなかった自分のモデル: {error}")


# 各機能の画面の最初に出す説明（詳しくない人向け）
TAB_HELP = {
    "conversion": (
        "動画や音声のファイル（mp4、mp3、m4a など）を、ほかの機能で使える wav に変えます。"
        "複数チャンネルのファイルは、全チャンネルを混ぜたもの（_mono.wav）と、チャンネルごとのもの（_ch1.wav、_ch2.wav …）を作ります。"
    ),
    "denoise": (
        "空調の音や雑音を小さくします（DeepFilterNet）。"
        "声がこもったりひずんだりすることもあり、書き起こしの精度が上がるとは限りません。聞き比べてから使ってください。"
    ),
    "transcription": (
        "誰がいつ話したか（話者分離）を調べ、短い沈黙で区切った発話のまとまり（IPU）ごとに文字にします。"
        "結果は IPU.csv（話者・開始と終了の時刻・書き起こし）に保存します。"
        "1人1マイクで録った音声は、話者分離の代わりにマイクごとに書き起こします。"
    ),
    "editing": (
        "書き起こし（IPU.csv）を表で確かめて直します。発話を選ぶと、その区間の音声と前後の会話の音声・書き起こしを確認できます。"
        "話者・時刻・書き起こしを直したり、行を足したり消したりできます。"
        "保存すると元の IPU.csv は日時付きで控えを残し、形態素解析・アラインメント・書き出しをやり直せます。"
        "数字や記号は、形態素解析で扱えるように読みに直して保存します（例: 3時 → 三時）。"
    ),
    "morphology": (
        "IPU.csv の書き起こしを単語（形態素）に区切り、品詞・読み・音素を付けます（MeCab と UniDic-CSJ）。"
        "結果は morpheme.csv に保存します。"
    ),
    "alignment": (
        "音声と書き起こしを照らし合わせて、各単語・各音素が何秒から何秒かを推定します（pydomino）。"
        "wav・IPU.csv・morpheme.csv が必要です。結果は word.csv・mora.csv・phoneme.csv などに保存します。"
    ),
    "export": (
        "書き起こしやアラインメントの結果（IPU.csv など）を、ELAN（.eaf）、Praat（.TextGrid）、"
        "会話分析の書式（番号付きの発話と、間・重なりの印）に書き出します。"
        "基礎統計量（話者ごとの発話時間・発話速度、会話全体の沈黙・重なりの時間）も出せます。"
        "コーパス作成では自動で書き出すので、CSV を直したあとに作り直すときなどに使います。"
    ),
    "queue": (
        "たくさんの音声を、1つずつ順番に自動で処理します。"
        "「IPU書き起こし」や「コーパス作成」の画面で設定を決めて「キューに追加」を押し、ここで「処理を開始」を押します。"
        "処理はこの画面とは別に進むので、ほかの作業を続けたり、画面を閉じたりしてもかまいません（とらのすけを終了すると止まります）。"
    ),
    "corpus": (
        "wav への変換から、書き起こし・形態素解析・アラインメントまでを続けて行います。"
        "はじめて使うときは、ここから始めるのがおすすめです。"
    ),
}


def _tab_help(key: str) -> None:
    st.caption(TAB_HELP[key])


def _ensure_startup_assets() -> None:
    if st.session_state.get("startup_assets_ready"):
        return

    with st.spinner("初回起動に必要な辞書とモデルを確認しています..."):
        initialize_app()
    st.session_state["startup_assets_ready"] = True


def _save_token_form() -> None:
    current_token = read_user_config().get("HUGGINGFACE_ACCESS_TOKEN", "")
    st.caption("とらのすけが使うモデルはトークンなしで取得できます。自分で用意した、取得に許可の要るモデルを使うときだけ設定してください。")
    token = st.text_input("Hugging Face アクセストークン", value=current_token, type="password")
    if st.button("トークンを保存"):
        save_huggingface_token(token)
        st.success("保存しました。")


def _device_selector(key: str) -> tuple[str | None, int | None]:
    devices = list_cuda_devices()
    options = ["自動"]
    option_values: dict[str, tuple[str | None, int | None]] = {"自動": (None, None)}

    for device in devices:
        label = (
            f"GPU {device['index']}: {device['name']} "
            f"({device['free_gb']}GB / {device['total_gb']}GB 空き)"
        )
        options.append(label)
        option_values[label] = ("cuda", int(device["index"]))

    if is_mps_available():
        label = "Apple GPU (MPS)"
        options.append(label)
        option_values[label] = ("mps", None)

    options.append("CPU")
    option_values["CPU"] = ("cpu", None)

    selected = st.selectbox("処理デバイス", options, key=key)
    return option_values[selected]


def _console_progress(value: float, message: str) -> None:
    width = 32
    normalized = max(0.0, min(1.0, value))
    filled = int(width * normalized)
    bar = "#" * filled + "-" * (width - filled)
    percent = int(normalized * 100)
    sys.stderr.write(f"\r[{bar}] {percent:3d}% {message}")
    sys.stderr.flush()
    if value >= 1.0:
        sys.stderr.write("\n")


def _streamlit_progress() -> tuple[object, object, object]:
    progress_bar = st.progress(0)
    status = st.empty()

    def update(value: float, message: str) -> None:
        progress_bar.progress(max(0, min(100, int(value * 100))))
        status.write(message)
        _console_progress(value, message)

    return update, progress_bar, status


def _enable_fault_log() -> None:
    global _FAULT_LOG_FILE
    if _FAULT_LOG_FILE is not None:
        return
    log_path = Path("/tmp/tranosuke_streamlit_fault.log")
    _FAULT_LOG_FILE = log_path.open("a", encoding="utf-8")
    faulthandler.enable(file=_FAULT_LOG_FILE, all_threads=True)


def _show_error(error: Exception) -> None:
    st.error(f"処理中にエラーが発生しました: {error}")
    st.code("".join(traceback.format_exception(type(error), error, error.__traceback__)))


def _conversion_tab() -> None:
    st.subheader("1. メディアを wav に変換")
    _tab_help("conversion")
    input_path = st.text_input("入力ファイル", key="convert_input")
    split_channels = st.checkbox("チャンネルごとの wav も出力する", value=True)
    if st.button("変換する", key="convert_run"):
        result = convert_media_to_wavs(input_path, split_channels=split_channels)
        st.success(f"モノラル wav を作成しました: {result.mixed_mono_wav}")
        if result.channel_wavs:
            st.write("チャンネル別 wav:")
            for path in result.channel_wavs:
                st.write(str(path))


def _denoise_tab() -> None:
    st.subheader("ノイズ低減")
    _tab_help("denoise")
    st.caption("初回実行時は、公式の DeepFilterNet バイナリを自動ダウンロードします。")
    input_path = st.text_input("入力ファイル", key="denoise_input")
    if st.button("ノイズ低減する", key="denoise_run"):
        output_path = denoise_media(input_path)
        st.success(f"ノイズ低減後のファイル: {output_path}")


def _transcription_tab() -> None:
    st.subheader("話者分離と IPU 書き起こし")
    _tab_help("transcription")
    input_path, recording_mode, remove_bleed = _recording_inputs("transcribe")
    quality_options = _quality_options()
    quality = st.radio("書き起こしモデル", list(quality_options), key="transcribe_quality")
    _custom_model_errors()
    context = _context_input("transcribe")
    segment_buffer_s = st.number_input(
        "話者区間の前後バッファ 秒",
        min_value=0.0,
        max_value=5.0,
        value=0.1,
        step=0.1,
        key="transcribe_segment_buffer",
    )
    pause_threshold_s = st.number_input(
        "無音分割閾値 秒",
        min_value=0.01,
        max_value=5.0,
        value=0.2,
        step=0.01,
        key="transcribe_pause_threshold",
    )
    min_ipu_s = st.number_input(
        "最小IPU長 秒",
        min_value=0.0,
        max_value=5.0,
        value=DEFAULT_MIN_IPU_MS / 1000,
        step=0.01,
        key="transcribe_min_ipu",
    )
    single_speaker = st.checkbox(
        "話者は1人（別話者と判定された区間も同じ話者にする）",
        value=False,
        key="transcribe_single_speaker",
    )
    num_speakers = _num_speakers_input("transcribe")
    normalize_volume = st.checkbox(
        "書き起こしの前に音量をそろえる",
        value=False,
        key="transcribe_normalize_volume",
    )
    device, device_index = _device_selector("transcribe_device")
    job_options = dict(
        recording_mode=recording_mode,
        remove_bleed=remove_bleed,
        model_name=quality_options[quality]["model_name"],
        beam_size=quality_options[quality]["beam_size"],
        pause_threshold_ms=int(pause_threshold_s * 1000),
        device=device,
        device_index=device_index,
        segment_buffer_s=segment_buffer_s,
        min_ipu_ms=int(round(min_ipu_s * 1000)),
        single_speaker=single_speaker,
        num_speakers=num_speakers,
        normalize_volume=normalize_volume,
        context=context,
    )
    run_column, queue_column = st.columns(2)
    with queue_column:
        _add_to_queue_button("transcribe", input_path, job_options)
    with run_column:
        run_now = st.button("書き起こす", key="transcribe_run")
    if run_now:
        progress_callback, _, _ = _streamlit_progress()
        try:
            csv_path, _ = transcribe_media_to_ipu_csv(input_path, progress_callback=progress_callback, **job_options)
        except Exception as error:
            _show_error(error)
            return
        st.success(f"IPU書き起こしを保存しました: {csv_path}")
        _show_recording_info(csv_path.parent)


def _morphology_tab() -> None:
    st.subheader("形態素解析")
    _tab_help("morphology")
    input_csv = st.text_input("IPU.csv のパス", key="morph_input")
    if st.button("形態素解析する", key="morph_run"):
        csv_path, _ = analyze_ipu_csv(input_csv)
        st.success(f"形態素解析結果を保存しました: {csv_path}")


def _alignment_tab() -> None:
    st.subheader("音素・単語アラインメント")
    _tab_help("alignment")
    audio_path = st.text_input("wav ファイル", key="align_audio")
    ipu_csv = st.text_input("IPU.csv", key="align_ipu")
    morph_csv = st.text_input("morpheme.csv", key="align_morph")
    alignment_buffer_s = st.number_input(
        "アラインメント前後バッファ 秒",
        min_value=0.0,
        max_value=5.0,
        value=0.1,
        step=0.1,
        key="align_buffer",
    )
    if st.button("アラインメントする", key="align_run"):
        import pandas as pd

        df_ipu = pd.read_csv(ipu_csv)
        # 記号など音素のない形態素は phonemes が空欄なので、NaN ではなく空文字列として読む
        df_morph = pd.read_csv(morph_csv, keep_default_na=False)
        result = align_phonemes_and_words(audio_path, df_ipu, df_morph, alignment_buffer_s=alignment_buffer_s)
        st.success(f"phoneme.csv: {result['phoneme_csv']}")
        st.success(f"word.csv: {result['word_csv']}")
        st.success(f"word2IPU.csv: {result['word2ipu_csv']}")
        st.success(f"phoneme2IPU.csv: {result['phoneme2ipu_csv']}")
        st.success(f"mora.csv: {result['mora_csv']}")
        st.success(f"mora2IPU.csv: {result['mora2ipu_csv']}")
        st.success(f"IPU.csv: {result['ipu_csv']}")


def _corpus_tab() -> None:
    st.subheader("コーパスを一括作成")
    _tab_help("corpus")
    input_path, recording_mode, remove_bleed = _recording_inputs("corpus")
    quality_options = _quality_options()
    quality = st.radio("書き起こしモデル", list(quality_options), key="corpus_quality")
    _custom_model_errors()
    context = _context_input("corpus")
    use_denoise = st.checkbox("先にノイズ低減を行う", value=False, key="corpus_denoise")
    segment_buffer_s = st.number_input(
        "話者区間の前後バッファ 秒",
        min_value=0.0,
        max_value=5.0,
        value=0.1,
        step=0.1,
        key="corpus_segment_buffer",
    )
    pause_threshold_s = st.number_input(
        "無音分割閾値 秒",
        min_value=0.01,
        max_value=5.0,
        value=0.2,
        step=0.01,
        key="corpus_pause_threshold",
    )
    min_ipu_s = st.number_input(
        "最小IPU長 秒",
        min_value=0.0,
        max_value=5.0,
        value=DEFAULT_MIN_IPU_MS / 1000,
        step=0.01,
        key="corpus_min_ipu",
    )
    single_speaker = st.checkbox(
        "話者は1人（別話者と判定された区間も同じ話者にする）",
        value=False,
        key="corpus_single_speaker",
    )
    num_speakers = _num_speakers_input("corpus")
    normalize_volume = st.checkbox(
        "書き起こしの前に音量をそろえる",
        value=False,
        key="corpus_normalize_volume",
    )
    device, device_index = _device_selector("corpus_device")
    job_options = dict(
        recording_mode=recording_mode,
        remove_bleed=remove_bleed,
        use_denoise=use_denoise,
        model_name=quality_options[quality]["model_name"],
        beam_size=quality_options[quality]["beam_size"],
        pause_threshold_ms=int(pause_threshold_s * 1000),
        device=device,
        device_index=device_index,
        segment_buffer_s=segment_buffer_s,
        min_ipu_ms=int(round(min_ipu_s * 1000)),
        single_speaker=single_speaker,
        num_speakers=num_speakers,
        normalize_volume=normalize_volume,
        context=context,
    )
    run_column, queue_column = st.columns(2)
    with queue_column:
        _add_to_queue_button("corpus", input_path, job_options)
    with run_column:
        run_now = st.button("コーパスを作成", key="corpus_run")
    if run_now:
        progress_callback, _, _ = _streamlit_progress()
        try:
            result = build_corpus(input_path, progress_callback=progress_callback, **job_options)
        except Exception as error:
            _show_error(error)
            return
        st.success(f"作成先: {result.recording.output_dir}")
        _show_recording_info(result.recording.output_dir)
        st.write(f"IPU.csv: {result.ipu_csv}")
        st.write(f"morpheme.csv: {result.morpheme_csv}")
        st.write(f"word.csv: {result.word_csv}")
        st.write(f"word2IPU.csv: {result.word2ipu_csv}")
        st.write(f"phoneme2IPU.csv: {result.phoneme2ipu_csv}")
        st.write(f"phoneme.csv: {result.phoneme_csv}")
        st.write(f"mora.csv: {result.mora_csv}")
        st.write(f"mora2IPU.csv: {result.mora2ipu_csv}")
        for path in result.exported.values():
            st.write(f"{path.name}: {path}")
        _show_stats(result.recording.output_dir)


def _add_to_queue_button(task: str, input_path, job_options: dict) -> None:
    if st.button("キューに追加", key=f"{task}_queue_add", help="今の設定で、あとで順番に処理するジョブとして登録します"):
        try:
            job = add_job(task, input_path, job_options)
        except Exception as error:
            _show_error(error)
            return
        st.success(f"キューに追加しました（{job['id']}）。「キュー」の画面で処理を開始できます。")


@st.fragment(run_every=5)
def _queue_status() -> None:
    """ジョブの一覧（5 秒ごとに更新する）。"""
    pid = worker_pid()
    st.write(f"ワーカー: 処理しています（プロセス {pid}）" if pid else "ワーカー: 止まっています")
    jobs = list_jobs()
    if not jobs:
        st.write("ジョブはありません。")
        return
    st.dataframe(
        [
            {
                "ID": job["id"],
                "状態": JOB_STATUSES.get(job["status"], job["status"]),
                "処理": JOB_TASKS[job["task"]],
                "入力": "\n".join(Path(path).name for path in job["inputs"]),
                "進み具合": f"{int(job['progress'] * 100)}%",
                "メッセージ": job.get("error") or job.get("message") or "",
                "結果のフォルダ": job.get("result_dir") or "",
            }
            for job in jobs
        ],
        hide_index=True,
        width="stretch",
    )


def _queue_tab() -> None:
    st.subheader("キュー（順番に自動で処理）")
    _tab_help("queue")
    if st.button("処理を開始", key="queue_start", type="primary"):
        pid = start_worker()
        st.success(f"処理を始めました（プロセス {pid}）")
    _queue_status()
    jobs = list_jobs()
    if jobs:
        labels = {job["id"]: f"{job['id']}（{JOB_STATUSES.get(job['status'], job['status'])}）" for job in jobs}
        selected = st.multiselect("ジョブを選ぶ", list(labels), format_func=labels.get, key="queue_selected")
        remove_column, retry_column, clear_column = st.columns(3)
        with remove_column:
            if st.button("選んだジョブを消す", key="queue_remove") and selected:
                for job_id in selected:
                    try:
                        remove_job(job_id)
                    except Exception as error:
                        _show_error(error)
                st.rerun()
        with retry_column:
            if st.button("選んだジョブをやり直す", key="queue_retry") and selected:
                for job_id in selected:
                    try:
                        retry_job(job_id)
                    except Exception as error:
                        _show_error(error)
                st.rerun()
        with clear_column:
            if st.button("終わったジョブを片付ける", key="queue_clear"):
                clear_finished()
                st.rerun()


def _show_stats(output_dir: Path) -> None:
    """基礎統計量の表を、列の説明つきで表示する。"""
    from tranosuke.stats import SPEAKER_COLUMNS, SUMMARY_COLUMNS

    for file_name, columns, title in [
        ("stats_speakers.csv", SPEAKER_COLUMNS, "話者ごとの基礎統計量"),
        ("stats_summary.csv", SUMMARY_COLUMNS, "会話全体の基礎統計量"),
    ]:
        path = Path(output_dir) / file_name
        if path.exists():
            st.write(title)
            st.dataframe(pd.read_csv(path, encoding="utf-8_sig").rename(columns=columns), hide_index=True)


def _editing_tab() -> None:
    from tranosuke.editing import (
        CONTEXT_MARGIN_S, confidence_by_ipu, confidence_key, context_audio, context_ipus,
        highlight_confidence, ipu_audio, load_ipus, redo_analysis, save_ipus,
    )

    st.subheader("書き起こしを確かめて直す")
    _tab_help("editing")
    output_dir = st.text_input("作業用フォルダ（IPU.csv があるフォルダ）", key="editing_dir")
    if st.button("読み込む", key="editing_load"):
        try:
            st.session_state["editing_table"] = load_ipus(output_dir)
            st.session_state["editing_loaded_dir"] = output_dir
            st.session_state["editing_revision"] = st.session_state.get("editing_revision", 0) + 1
        except Exception as error:
            _show_error(error)
            return
    table = st.session_state.get("editing_table")
    if table is None or st.session_state.get("editing_loaded_dir") != output_dir:
        return

    revision = st.session_state.get("editing_revision", 0)
    table = table.sort_values(["confidence", "startTime", "speaker"], na_position="last").reset_index(drop=True)
    edited = st.data_editor(
        table[["speaker", "startTime", "endTime", "IPU", "confidence"]],
        disabled=["confidence"],
        num_rows="dynamic",
        width="stretch",
        key=f"editing_editor_{revision}",
        column_config={
            "speaker": st.column_config.TextColumn("話者", required=True),
            "startTime": st.column_config.NumberColumn("開始（秒）", format="%.3f", required=True),
            "endTime": st.column_config.NumberColumn("終了（秒）", format="%.3f", required=True),
            "IPU": st.column_config.TextColumn("書き起こし", width="large"),
            "confidence": st.column_config.NumberColumn("最低トークン確率", format="%.3f"),
        },
    )
    if len(edited):
        choices = list(range(len(edited)))
        row_index = st.selectbox(
            "確認する発話",
            choices,
            format_func=lambda i: f"{i + 1}: {edited.iloc[i]['speaker']} {edited.iloc[i]['startTime']} 秒 {edited.iloc[i]['IPU']}",
            key=f"editing_listen_{revision}",
        )
        row = edited.iloc[row_index]
        scores = confidence_by_ipu(table).get(confidence_key(row), (None, None))[1]
        highlighted = highlight_confidence(row["IPU"], scores, threshold=0.5)
        if highlighted:
            st.caption("黄色は生成トークン確率が50%未満の文字です。")
            st.markdown(highlighted, unsafe_allow_html=True)
        st.caption("選択した区間の音声")
        try:
            start, end = float(row["startTime"]), float(row["endTime"])
            audio, sample_rate = ipu_audio(output_dir, str(row["speaker"]), start, end)
            st.audio(audio, sample_rate=sample_rate)
        except (TypeError, ValueError, OSError, RuntimeError) as error:
            st.warning(f"選択した区間の音声を読めませんでした: {error}")

        st.caption(f"前後 {CONTEXT_MARGIN_S:g} 秒を含む会話の音声（全話者）")
        try:
            audio, sample_rate = context_audio(output_dir, float(row["startTime"]), float(row["endTime"]))
            st.audio(audio, sample_rate=sample_rate)
        except (TypeError, ValueError, OSError, RuntimeError) as error:
            st.warning(f"前後の音声を読めませんでした: {error}")
        st.dataframe(
            context_ipus(edited, row_index).rename(
                columns={"speaker": "話者", "startTime": "開始（秒）", "endTime": "終了（秒）", "IPU": "書き起こし"}
            ),
            hide_index=True,
            column_config={
                "開始（秒）": st.column_config.NumberColumn(format="%.3f"),
                "終了（秒）": st.column_config.NumberColumn(format="%.3f"),
            },
        )

    save_column, redo_column = st.columns(2)
    with save_column:
        save = st.button("保存する", key="editing_save")
    with redo_column:
        redo = st.button("保存して、変更した発話を再解析する", key="editing_redo", type="primary")
    if save or redo:
        to_save = edited.copy()
        to_save["filename"] = table["filename"].iloc[0] if len(table) else ""
        try:
            ipu_path, backup = save_ipus(output_dir, to_save)
        except Exception as error:
            _show_error(error)
            return
        st.session_state["editing_table"] = load_ipus(output_dir)
        st.session_state["editing_revision"] = revision + 1
        st.success(f"保存しました: {ipu_path}" + (f"（元のファイルの控え: {backup.name}）" if backup else ""))
        if redo:
            progress_callback, _, _ = _streamlit_progress()
            try:
                redo_analysis(output_dir, progress_callback=progress_callback)
            except Exception as error:
                _show_error(error)
                return
            st.success("形態素解析・アラインメント・書き出しをやり直しました。")
            _show_stats(Path(output_dir).expanduser())


def _export_tab() -> None:
    st.subheader("ELAN・Praat・会話分析の書式に書き出す")
    _tab_help("export")
    output_dir = st.text_input("作業用フォルダ（IPU.csv があるフォルダ）", key="export_dir")
    formats = st.multiselect(
        "書き出す形式", list(EXPORT_FORMATS), default=list(EXPORT_FORMATS), format_func=EXPORT_FORMATS.get, key="export_formats"
    )
    if st.button("書き出す", key="export_run"):
        try:
            written = export_annotations(output_dir, formats=formats)
        except Exception as error:
            _show_error(error)
            return
        for path in written.values():
            st.success(f"書き出しました: {path}")
        _show_stats(Path(output_dir).expanduser())


def main() -> None:
    _enable_fault_log()
    st.set_page_config(page_title="とらのすけ", layout="wide")
    icon_path = Path(__file__).resolve().parent.parent / "asset" / "tranosuke.png"
    st.image(str(icon_path), width=180)
    st.title("とらのすけ")

    try:
        _ensure_startup_assets()
        if not st.session_state.get("startup_status_shown"):
            st.success("起動に必要な辞書とモデルを確認しました。")
            st.session_state["startup_status_shown"] = True
    except Exception as error:
        st.error(f"初期化に失敗しました: {error}")
        st.stop()

    check_column, quit_column = st.columns([4, 1])
    with check_column:
        if st.button("辞書とモデルを再確認する"):
            initialize_app()
            st.success("再確認が完了しました。")
    with quit_column:
        _quit_button()

    with st.expander("アクセストークン設定"):
        _save_token_form()

    tabs = st.tabs(
        ["wav変換", "ノイズ低減", "IPU書き起こし", "書き起こしの修正", "形態素解析", "アラインメント", "書き出し", "コーパス作成", "キュー"]
    )
    tab_functions = [
        _conversion_tab,
        _denoise_tab,
        _transcription_tab,
        _editing_tab,
        _morphology_tab,
        _alignment_tab,
        _export_tab,
        _corpus_tab,
        _queue_tab,
    ]
    for tab, tab_function in zip(tabs, tab_functions):
        with tab:
            tab_function()


if __name__ == "__main__":
    main()
