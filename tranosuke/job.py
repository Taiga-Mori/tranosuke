"""画面から始める処理を、1 件ずつ別のプロセスで行う。

処理中は次の処理を始められない。処理のようすは ~/.tranosuke/job/job.json に書き、画面はそれを読む。
重い処理（torch のモデル）は画面のサーバとは別のプロセスで動かすので、中止はそのプロセスを止めるだけでよい。
とらのすけを終了するときは、処理も止める（tranosuke.web.server が cancel_job を呼ぶ）。

子のプロセスは `python -m tranosuke.job <job.json>`（固めたアプリでは `<本体> --run-job <job.json>`）。
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from tranosuke.config import get_app_paths

JOB_TASKS = {
    "corpus": "コーパス作成", "convert": "wav への変換", "bleed": "回り込み除去", "denoise": "ノイズ除去",
    "transcribe": "書き起こし", "normalize": "書き起こしの整え", "morph": "形態素解析", "align": "アラインメント",
    "luu": "LUU 作成", "export": "書き出し", "anonymize": "伏せ字", "check_model": "モデルの試し",
    "redo": "直した書き起こしの反映",
}
JOB_STATUSES = {"running": "処理中", "done": "完了", "failed": "失敗", "cancelled": "中止", "interrupted": "中断"}
# 進み具合をファイルに書く間隔（秒）
PROGRESS_WRITE_INTERVAL_S = 2.0
# 中止のとき、止まるのを待つ時間（秒）。過ぎたら強制的に止める
CANCEL_GRACE_S = 5.0

# このプロセス（画面のサーバ）が起こした子のプロセス
_process: subprocess.Popen | None = None
# 記録を書いてから子の pid を書き足すまでのあいだに current_job() が「子がいない」と決めないように、両方をこれで囲む
_start_lock = threading.RLock()


def job_dir() -> Path:
    directory = get_app_paths().cache_dir / "job"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _job_path() -> Path:
    return job_dir() / "job.json"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _write_job(job: dict, path: Path | None = None) -> None:
    path = path or _job_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def _read_job(path: Path | None = None) -> dict | None:
    try:
        return json.loads((path or _job_path()).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _process_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if _process is not None and _process.pid == pid:
        return _process.poll() is None
    if sys.platform == "win32":
        result = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
        return str(pid) in result.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def current_job() -> dict | None:
    """いまの（または最後の）処理。処理中のまま子のプロセスがいなくなっていたら「中断」にする。"""
    with _start_lock:
        return _current_job()


def _current_job() -> dict | None:
    job = _read_job()
    if job is None:
        return None
    if job["status"] == "running" and not _process_alive(job.get("pid")):
        # 子が最後に書いたものを読み直してから決める（ちょうど終わったところかもしれない）
        job = _read_job() or job
        if job["status"] == "running":
            code = _process.returncode if _process is not None and _process.pid == job.get("pid") else None
            reason = f"（終了コード {code}）" if code is not None else ""
            job.update(status="interrupted", finished=_now(), error=f"処理のプロセスが途中で止まりました{reason}")
            _write_job(job)
    return job


def is_running() -> bool:
    job = current_job()
    return job is not None and job["status"] == "running"


def _command(path: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        # PyInstaller で固めたアプリでは、本体を「処理のプロセスとして」起動する（packaging/tranosuke_app.py）
        return [sys.executable, "--run-job", str(path)]
    return [sys.executable, "-m", "tranosuke.job", str(path)]


def start_job(task: str, inputs: list[str], options: dict | None = None, name: str = "") -> dict:
    with _start_lock:
        return _start_job(task, inputs, options, name)


def _start_job(task: str, inputs: list[str], options: dict | None = None, name: str = "") -> dict:
    """処理を始める。ほかの処理が動いていれば ValueError。"""
    global _process

    if task not in JOB_TASKS:
        raise ValueError(f"処理の種類は {' / '.join(JOB_TASKS)} のどれかです（{task}）")
    paths = [str(Path(path).expanduser().resolve()) for path in inputs if str(path).strip()]
    if not paths:
        raise ValueError("入力ファイルを指定してください")
    missing = [path for path in paths if not Path(path).exists()]
    if missing:
        raise FileNotFoundError("入力ファイルが見つかりません: " + ", ".join(missing))
    if is_running():
        raise ValueError("ほかの処理が終わるまで待ってください（中止もできます）")
    job = {
        "id": datetime.now().strftime("%Y%m%d-%H%M%S-%f"),
        "task": task,
        "name": name or Path(paths[0]).stem,
        "inputs": paths,
        "options": options or {},
        "status": "running",
        "started": _now(),
        "finished": None,
        "progress": 0.0,
        "message": "始めています",
        "error": None,
        "result_dir": None,
        "outputs": [],
        "report": [],
        "pid": None,
        "log": str(job_dir() / "job.log"),
    }
    path = _job_path()
    _write_job(job, path)
    log = open(job["log"], "w", encoding="utf-8")
    kwargs = {"stdout": log, "stderr": log, "stdin": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        # 子が起こしたプロセス（アラインメントなど）もまとめて止められるように、別のグループにする
        kwargs["start_new_session"] = True
    try:
        _process = subprocess.Popen(_command(path), **kwargs)
    finally:
        log.close()
    # 子が先に書いていても上書きしないよう、読み直して pid だけ足す
    latest = _read_job(path) or job
    latest["pid"] = _process.pid
    _write_job(latest, path)
    return latest


def _kill(pid: int) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    deadline = time.monotonic() + CANCEL_GRACE_S
    while time.monotonic() < deadline and _process_alive(pid):
        if _process is not None and _process.pid == pid:
            _process.poll()
        time.sleep(0.1)
    if _process_alive(pid):
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def cancel_job() -> dict | None:
    """処理中なら止めて「中止」にする。止めた処理（なければ None）を返す。"""
    job = current_job()
    if job is None or job["status"] != "running":
        return None
    if job.get("pid"):
        _kill(job["pid"])
    if _process is not None:
        try:
            _process.wait(timeout=CANCEL_GRACE_S)
        except subprocess.TimeoutExpired:
            pass
    job = _read_job() or job
    if job["status"] == "running":
        job.update(status="cancelled", finished=_now(), message="中止しました")
        _write_job(job)
    return job


def forget_finished_job() -> None:
    """終わった処理の記録を消す（とらのすけを開き直したときは、前の処理を出さない）。"""
    job = current_job()
    if job is not None and job["status"] != "running":
        _job_path().unlink(missing_ok=True)


def _audio_for_alignment(paths: list[str], df_ipu, folder: Path):
    """アラインメントに渡す音声。1 本ならそのまま、話者ごとの複数本なら IPU.csv の話者（名前順）に順に当てる。

    wav でないもの（動画など）は、先に 16 kHz の wav にする。
    """
    from tranosuke.media import convert_media_to_wavs

    wavs = []
    for path in paths:
        source = Path(path)
        if source.suffix.lower() != ".wav":
            source = convert_media_to_wavs(source, output_dir=folder, split_channels=False).mixed_mono_wav
        wavs.append(str(source))
    if len(wavs) == 1:
        return wavs[0]
    speakers = sorted(df_ipu["speaker"].astype(str).unique())
    if len(speakers) != len(wavs):
        raise ValueError(f"IPU.csv の話者は {len(speakers)} 人（{'・'.join(speakers)}）ですが、音声は {len(wavs)} 本です。"
                         "1 本の音声か、話者と同じ数の音声を入れてください")
    return dict(zip(speakers, wavs))


def _run_task(job: dict, progress) -> None:
    import pandas as pd

    from tranosuke.config import initialize_app

    options = dict(job["options"])
    inputs = job["inputs"]
    task = job["task"]
    outputs: list[str] = []
    if task == "corpus":
        from tranosuke.corpus import build_corpus

        initialize_app(include_denoise=bool(options.get("use_denoise")))
        result = build_corpus(inputs[0] if len(inputs) == 1 else inputs, progress_callback=progress, **options)
        job["result_dir"] = str(result.recording.output_dir)
        # できたもの（隠した CSV は除く）
        outputs = sorted(str(p) for p in Path(job["result_dir"]).iterdir() if p.is_file() and not p.name.startswith("."))
    elif task == "convert":
        from tranosuke.media import convert_media_to_wavs

        initialize_app()
        for number, path in enumerate(inputs):
            progress(number / len(inputs), f"wav にしています: {Path(path).name}")
            result = convert_media_to_wavs(path, output_dir=options.get("output_dir"),
                                           split_channels=options.get("split_channels", True))
            outputs += [str(result.mixed_mono_wav)] + [str(p) for p in result.channel_wavs]
        job["result_dir"] = str(Path(outputs[0]).parent)
    elif task == "bleed":
        from tranosuke.bleed import remove_bleed

        initialize_app()
        cleaned = remove_bleed(inputs, progress_callback=progress, **options)
        outputs = [str(p) for p in cleaned]
        job["result_dir"] = str(cleaned[0].parent)
    elif task == "denoise":
        from tranosuke.denoise import denoise_media

        initialize_app(include_denoise=True)
        outputs = [str(denoise_media(path, progress_callback=progress, **options)) for path in inputs]
        job["result_dir"] = str(Path(outputs[0]).parent)
    elif task == "transcribe":
        from tranosuke.transcription import transcribe_media_to_ipu_csv

        initialize_app()
        csv_path, _ = transcribe_media_to_ipu_csv(inputs[0] if len(inputs) == 1 else inputs,
                                                  progress_callback=progress, **options)
        outputs = [str(csv_path)]
        job["result_dir"] = str(Path(csv_path).parent)
    elif task == "normalize":
        import shutil

        from tranosuke.transcription import normalize_ipu_table

        source = Path(inputs[0])
        progress(0.2, "書き起こしを整えています")
        table = pd.read_csv(source)
        cleaned = normalize_ipu_table(table, min_ipu_ms=int(options.get("min_ipu_ms", 100)))
        # 元のファイルは日時つきの控えを残してから上書きする（書き起こしの修正と同じ）
        backup = source.with_name(f"{source.name}.{datetime.now().strftime('%Y%m%d-%H%M%S')}.bak")
        shutil.copy2(source, backup)
        cleaned.to_csv(source, encoding="utf-8_sig", index=False)
        outputs = [str(source), str(backup)]
        job["report"] = [f"{len(table)} 件のうち {len(table) - len(cleaned)} 件を除き、{len(cleaned)} 件にしました",
                         f"元のファイルの控え: {backup.name}"]
        job["result_dir"] = str(source.parent)
    elif task == "morph":
        from tranosuke.morphology import analyze_ipu_csv

        initialize_app()
        progress(0.2, "形態素解析をしています")
        target = Path(options["output_dir"]) / "morpheme.csv" if options.get("output_dir") else None
        csv_path, table = analyze_ipu_csv(inputs[0], output_csv_path=target)
        outputs = [str(csv_path)]
        job["report"] = [f"{table['IPUID'].nunique()} 発話から {len(table)} 個の形態素"]
        job["result_dir"] = str(Path(csv_path).parent)
    elif task == "align":
        from tranosuke.alignment import align_phonemes_and_words
        from tranosuke.morphology import analyze_ipus

        initialize_app()
        ipu_path = Path(options["ipu"])
        folder = Path(options.get("output_dir") or ipu_path.parent)
        folder.mkdir(parents=True, exist_ok=True)
        df_ipu = pd.read_csv(ipu_path)
        if options.get("morpheme"):
            # 記号など音素のない形態素は phonemes が空欄なので、NaN ではなく空文字列として読む
            df_morph = pd.read_csv(options["morpheme"], keep_default_na=False)
        else:
            progress(0.05, "形態素解析をしています")
            df_morph = analyze_ipus(df_ipu)
            df_morph.to_csv(folder / "morpheme.csv", encoding="utf-8_sig", index=False)
            outputs.append(str(folder / "morpheme.csv"))
        progress(0.15, "音素・単語のアラインメントをしています")
        audio = _audio_for_alignment(options["audio"], df_ipu, folder)
        result = align_phonemes_and_words(audio, df_ipu, df_morph, output_dir=folder)
        outputs += [str(result[key]) for key in ("phoneme_csv", "word_csv", "mora_csv", "word2ipu_csv",
                                                 "phoneme2ipu_csv", "mora2ipu_csv", "ipu_csv")]
        job["result_dir"] = str(folder)
    elif task == "luu":
        from tranosuke.luu import build_luus_from_word_csv

        progress(0.2, "LUU を作っています")
        result = build_luus_from_word_csv(inputs[0], output_dir=options.get("output_dir"))
        outputs = [str(result["luu_csv"]), str(result["word2luu_csv"])]
        job["result_dir"] = str(Path(outputs[0]).parent)
    elif task == "export":
        from tranosuke.corpus import HIDDEN_CSV_DIR, _hide_csv, restore_csv
        from tranosuke.export import export_annotations

        folder = Path(inputs[0])
        progress(0.2, "書き出しています")
        # CSV を隠しフォルダに入れた出力なら、いったん出して書き出し、また隠す
        hidden = (folder / HIDDEN_CSV_DIR / "IPU.csv").is_file() and not (folder / "IPU.csv").is_file()
        if hidden:
            restore_csv(folder)
        written = export_annotations(folder, formats=options["formats"])
        if hidden:
            _hide_csv(folder)
        outputs = [str(p) for p in written.values()]
        job["result_dir"] = str(folder)
    elif task == "anonymize":
        from tranosuke.anonymize import anonymize

        initialize_app()
        progress(0.2, "伏せ字にしています")
        destination = anonymize(inputs[0], set(options.get("selected") or []), spans=options.get("spans") or [])
        outputs = [str(destination)]
        job["report"] = [f"伏せた語: {len(options.get('selected') or [])} 語",
                         f"ピー音にした区間: {len(options.get('spans') or [])} か所"]
        job["result_dir"] = str(destination)
    elif task == "check_model":
        from tranosuke.check_model import check_custom_model

        initialize_app()
        progress(0.1, "モデルを読み込んでいます")
        model, results = check_custom_model(options["model"], options.get("audio") or None)
        report = [f"モデル: {model.name}（{model.label}、{model.backend}）"]
        for result in results:
            report += [f"{Path(result.source).name} {result.start:.1f}〜{result.end:.1f} 秒",
                       f"　生の出力: {result.raw}", f"　後処理後: {result.cleaned}"]
            if result.has_leftover:
                report.append("　注意: 後処理のあとに括弧などが残っています")
        leftovers = sum(result.has_leftover for result in results)
        report.append(f"{len(results)} 区間を書き起こしました。括弧などが残った区間: {leftovers}")
        job["report"] = report
    elif task == "redo":
        # 画面で直した IPU.csv を使い、形態素解析・アラインメント・書き出しをやり直す
        from tranosuke.corpus import _hide_csv
        from tranosuke.editing import redo_analysis

        initialize_app()
        folder = Path(inputs[0]).parent
        result = redo_analysis(folder, progress_callback=progress)
        if options.get("hide_csv"):
            _hide_csv(folder)
        job["result_dir"] = str(folder)
    job["outputs"] = outputs


def run_job_file(path: str | Path) -> int:
    """子のプロセスの中身: job.json の処理を行い、進み具合と結果を書き戻す。"""
    path = Path(path)
    job = _read_job(path)
    if job is None:
        print(f"処理の記録が読めません: {path}", file=sys.stderr)
        return 1
    last_write = 0.0

    def progress(value: float, message: str) -> None:
        nonlocal last_write
        job.update(progress=round(float(value), 3), message=message)
        if time.time() - last_write >= PROGRESS_WRITE_INTERVAL_S or value >= 1.0:
            # 親が pid を足したあとの記録を消さないように、pid は読み直して残す
            job["pid"] = (_read_job(path) or {}).get("pid", job.get("pid"))
            _write_job(job, path)
            last_write = time.time()

    def stop(signum, frame):  # noqa: ARG001
        raise KeyboardInterrupt

    if sys.platform != "win32":
        signal.signal(signal.SIGTERM, stop)
    code = 0
    try:
        _run_task(job, progress)
        job.update(status="done", progress=1.0, message="完了しました")
    except KeyboardInterrupt:
        job.update(status="cancelled", message="中止しました")
        code = 130
    except BaseException as error:  # noqa: BLE001 失敗を画面に出す
        traceback.print_exc()
        # 入れたものが正しくないとき（ValueError など）は、文だけを出す
        expected = isinstance(error, (ValueError, FileNotFoundError)) and str(error)
        job.update(status="failed", error=str(error) if expected else f"{type(error).__name__}: {error}")
        code = 1
    finally:
        job["pid"] = (_read_job(path) or {}).get("pid", job.get("pid"))
        job["finished"] = _now()
        _write_job(job, path)
    return code


if __name__ == "__main__":
    sys.exit(run_job_file(sys.argv[1]))
