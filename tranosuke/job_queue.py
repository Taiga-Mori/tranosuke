"""複数の音声を登録しておき、1 件ずつ順番に自動で処理する（キュー）。

ジョブは ~/.tranosuke/queue/jobs/<ID>.json に保存するので、とらのすけを閉じても残る。処理は GUI とは別の
ワーカープロセス（tranosuke queue run）が行い、1 件失敗しても次のジョブに進む。ワーカーは同時に 1 つだけ動く。
"""

import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from tranosuke.config import get_app_paths

JOB_TASKS = {"corpus": "コーパス作成", "transcribe": "IPU書き起こし",
             "bleed": "回り込み除去", "denoise": "ノイズ除去", "redo": "直した書き起こしの反映"}
JOB_STATUSES = {"waiting": "待ち", "running": "処理中", "done": "完了", "failed": "失敗", "interrupted": "中断"}
# 進み具合をファイルに書く間隔（秒）
PROGRESS_WRITE_INTERVAL_S = 2.0


def queue_dir() -> Path:
    directory = get_app_paths().cache_dir / "queue"
    (directory / "jobs").mkdir(parents=True, exist_ok=True)
    (directory / "logs").mkdir(parents=True, exist_ok=True)
    return directory


def _job_path(job_id: str) -> Path:
    return queue_dir() / "jobs" / f"{job_id}.json"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _write_job(job: dict) -> None:
    path = _job_path(job["id"])
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def read_job(job_id: str) -> dict:
    return json.loads(_job_path(job_id).read_text(encoding="utf-8"))


def add_job(task: str, inputs: str | list[str], options: dict | None = None) -> dict:
    """ジョブを登録する。options は build_corpus / transcribe_media_to_ipu_csv にそのまま渡す設定。"""
    if task not in JOB_TASKS:
        raise ValueError(f"処理の種類は {' / '.join(JOB_TASKS)} のどれかです（{task}）")
    paths = inputs if isinstance(inputs, list) else [inputs]
    paths = [str(Path(path).expanduser().resolve()) for path in paths if str(path).strip()]
    if not paths:
        raise ValueError("入力ファイルを指定してください")
    missing = [path for path in paths if not Path(path).exists()]
    if missing:
        raise FileNotFoundError("入力ファイルが見つかりません: " + ", ".join(missing))
    job_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    job = {
        "id": job_id,
        "task": task,
        "inputs": paths,
        "options": options or {},
        "status": "waiting",
        "created": _now(),
        "started": None,
        "finished": None,
        "progress": 0.0,
        "message": "",
        "error": None,
        "result_dir": None,
        "log": str(queue_dir() / "logs" / f"{job_id}.log"),
    }
    _write_job(job)
    return job


def list_jobs() -> list[dict]:
    jobs = []
    for path in sorted((queue_dir() / "jobs").glob("*.json")):
        try:
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return jobs


def remove_job(job_id: str) -> None:
    """待ち・完了・失敗・中断のジョブを消す（処理中のものは消せない）。"""
    job = read_job(job_id)
    if job["status"] == "running" and worker_pid() is not None:
        raise ValueError("処理中のジョブは消せません")
    _job_path(job_id).unlink(missing_ok=True)


def clear_finished() -> int:
    """完了・失敗・中断のジョブをまとめて消す。消した数を返す。"""
    count = 0
    for job in list_jobs():
        if job["status"] in ("done", "failed", "interrupted"):
            _job_path(job["id"]).unlink(missing_ok=True)
            count += 1
    return count


def retry_job(job_id: str) -> None:
    """失敗・中断したジョブを待ちに戻す。"""
    job = read_job(job_id)
    if job["status"] not in ("failed", "interrupted"):
        raise ValueError("やり直せるのは、失敗または中断したジョブだけです")
    job.update(status="waiting", started=None, finished=None, progress=0.0, message="", error=None)
    _write_job(job)


def _lock_path() -> Path:
    return queue_dir() / "worker.lock"


def _process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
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


def worker_pid() -> int | None:
    """動いているワーカーのプロセス番号（動いていなければ None）。"""
    path = _lock_path()
    if not path.exists():
        return None
    try:
        pid = int(path.read_text().strip())
    except ValueError:
        return None
    return pid if _process_alive(pid) else None


def _acquire_lock() -> bool:
    if worker_pid() is not None:
        return False
    path = _lock_path()
    path.unlink(missing_ok=True)
    try:
        with open(path, "x") as file:
            file.write(str(os.getpid()))
    except FileExistsError:
        return False
    return True


def _mark_interrupted_jobs() -> None:
    """ワーカーが落ちて「処理中」のまま残ったジョブを「中断」にする。"""
    for job in list_jobs():
        if job["status"] == "running":
            job.update(status="interrupted", finished=_now(), error="ワーカーが途中で止まりました")
            _write_job(job)


def _run_job(job: dict) -> None:
    from tranosuke.corpus import build_corpus
    from tranosuke.transcription import transcribe_media_to_ipu_csv

    last_write = 0.0

    def progress(value: float, message: str) -> None:
        nonlocal last_write
        job.update(progress=round(float(value), 3), message=message)
        if time.time() - last_write >= PROGRESS_WRITE_INTERVAL_S or value >= 1.0:
            _write_job(job)
            last_write = time.time()

    inputs = job["inputs"][0] if len(job["inputs"]) == 1 else job["inputs"]
    if job["task"] == "corpus":
        result = build_corpus(inputs, progress_callback=progress, **job["options"])
        job["result_dir"] = str(result.recording.output_dir)
    elif job["task"] == "bleed":
        from tranosuke.bleed import remove_bleed

        cleaned = remove_bleed(job["inputs"], progress_callback=progress, **job["options"])
        job["result_dir"] = str(cleaned[0].parent)
    elif job["task"] == "redo":
        # 画面で直した IPU.csv を使い、形態素解析・アラインメント・書き出しをやり直す
        from tranosuke.corpus import _hide_csv
        from tranosuke.editing import redo_analysis

        folder = Path(job["inputs"][0]).parent
        result = redo_analysis(folder, progress_callback=progress)
        if job["options"].get("hide_csv"):
            _hide_csv(folder, exclude=set(result["exported"].values()))
        job["result_dir"] = str(folder)
    elif job["task"] == "denoise":
        from tranosuke.denoise import denoise_media

        outputs = [denoise_media(path, progress_callback=progress, **job["options"]) for path in job["inputs"]]
        job["result_dir"] = str(outputs[0].parent)
    else:
        csv_path, _ = transcribe_media_to_ipu_csv(inputs, progress_callback=progress, **job["options"])
        job["result_dir"] = str(Path(csv_path).parent)


def run_queue(stop_when_empty: bool = True) -> int:
    """待ちのジョブを 1 件ずつ処理する。ほかのワーカーが動いていれば何もしない。処理した件数を返す。"""
    if not _acquire_lock():
        print(f"ほかのワーカーが動いています（プロセス {worker_pid()}）", file=sys.stderr)
        return 0
    processed = 0
    try:
        _mark_interrupted_jobs()
        while True:
            waiting = [job for job in list_jobs() if job["status"] == "waiting"]
            if not waiting:
                if stop_when_empty:
                    break
                time.sleep(5)
                continue
            job = waiting[0]
            job.update(status="running", started=_now(), progress=0.0, message="開始しました")
            _write_job(job)
            log_path = Path(job["log"])
            with open(log_path, "a", encoding="utf-8") as log:
                stdout, stderr = sys.stdout, sys.stderr
                sys.stdout = sys.stderr = log
                try:
                    _run_job(job)
                    job.update(status="done", progress=1.0, message="完了しました")
                except BaseException as error:  # noqa: BLE001 失敗しても次のジョブへ進む（Ctrl+C は下で止める）
                    traceback.print_exc(file=log)
                    job.update(status="failed", error=f"{type(error).__name__}: {error}")
                    if isinstance(error, KeyboardInterrupt):
                        job.update(status="interrupted")
                        raise
                finally:
                    sys.stdout, sys.stderr = stdout, stderr
                    job["finished"] = _now()
                    _write_job(job)
            processed += 1
    finally:
        _lock_path().unlink(missing_ok=True)
    return processed


def start_worker() -> int:
    """ワーカーを別プロセスで起動する（既に動いていればそのプロセス番号を返す）。"""
    running = worker_pid()
    if running is not None:
        return running
    if getattr(sys, "frozen", False):
        # PyInstaller で固めたアプリでは、本体を「ワーカーとして」起動する（app.py の --queue-worker）
        command = [sys.executable, "--queue-worker"]
    else:
        command = [sys.executable, "-m", "tranosuke", "queue", "run"]
    log = open(queue_dir() / "worker.log", "a", encoding="utf-8")
    kwargs = {"stdout": log, "stderr": log, "stdin": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(command, **kwargs)
    return process.pid
