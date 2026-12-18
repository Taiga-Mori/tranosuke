"""とらのすけの画面（ブラウザで開くローカルのサーバ）。

PANDA・CAMO・EAGLE と同じ作り: Python 標準の HTTP サーバが static/ の画面と API を出し、重い処理は
キュー（tranosuke.job_queue）のワーカープロセスが 1 件ずつ行う。サーバは既定で 127.0.0.1 だけで待ち受ける。

書き起こしの修正（IPU.csv を表で直し、音声で確かめ、形態素解析・アラインメント・書き出しをやり直す）も
この画面に入っている（/api/editing・/api/clip・/api/editing/save・/api/editing/export）。

使い方: `tranosuke app`（ブラウザで開く）、デスクトップアプリは tranosuke.web.desktop。
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"index.html", "app.js", "icons.js", "style.css", "tranosuke-icon.png"}
# 一覧に出すメディアファイルの拡張子（ffmpeg で読めるもの）
MEDIA_SUFFIXES = {
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff",
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".mts", ".mpg", ".mpeg",
}
# 画面で選べる書き出しの形式（CSV は作業用のデータそのもの）
OUTPUT_FORMATS = ("csv", "eaf")
# 画面で選べる処理（キューの仕事の種類。tranosuke.job_queue.JOB_TASKS の一部）
TASKS = ("corpus", "bleed", "denoise")

# デスクトップアプリ（pywebview）では、OS のファイル選択の窓をこれで開く（desktop.py が設定する）。
# 引数は (選ぶもの "files" か "folder", 最初に開くフォルダ)、戻り値は選んだパスのリスト（取り消しなら空）。
native_picker: Callable[[str, str], list[str]] | None = None


def _media_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_SUFFIXES and not p.name.startswith("."))


def browse(path: str | None) -> dict:
    """画面の中のファイル一覧に出すもの: フォルダとメディアファイル。"""
    folder = Path(path or Path.home()).expanduser()
    if folder.is_file():
        folder = folder.parent
    folder = folder.resolve()
    if not folder.is_dir():
        raise ValueError(f"フォルダが見つかりません: {folder}")
    entries = [item for item in folder.iterdir() if not item.name.startswith(".")]
    return {
        "path": str(folder),
        "parent": str(folder.parent),
        "home": str(Path.home()),
        "directories": sorted(item.name for item in entries if item.is_dir()),
        "files": [{"name": p.name, "path": str(p), "size": p.stat().st_size} for p in _media_files(folder)],
    }


def check_paths(paths: list[str]) -> list[dict]:
    """書き込まれたパスを確かめる。フォルダならその中のメディアファイルに広げる。"""
    found = []
    for raw in paths:
        text = str(raw).strip().strip('"').strip("'")
        if not text:
            continue
        path = Path(text).expanduser()
        if path.is_dir():
            found += [{"path": str(p.resolve()), "name": p.name, "ok": True} for p in _media_files(path)]
        else:
            found.append({"path": str(path.resolve()) if path.exists() else text, "name": path.name,
                          "ok": path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES})
    return found


def _system_picker(kind: str, start: str) -> list[str] | None:
    """ブラウザで開いているときの OS のファイル選択（macOS は Finder、Linux は zenity）。使えなければ None。"""
    if sys.platform == "darwin" and shutil.which("osascript"):
        if kind == "folder":
            script = ['on run argv', 'set chosen to choose folder default location (POSIX file (item 1 of argv))',
                      'return POSIX path of chosen', 'end run']
        else:
            script = ['on run argv',
                      'set chosen to choose file default location (POSIX file (item 1 of argv)) with multiple selections allowed',
                      'set out to ""', 'repeat with f in chosen', 'set out to out & POSIX path of f & linefeed', 'end repeat',
                      'return out', 'end run']
        command = ["osascript"] + [part for line in script for part in ("-e", line)] + [start]
    elif sys.platform.startswith("linux") and shutil.which("zenity") and os.environ.get("DISPLAY"):
        command = ["zenity", "--file-selection", f"--filename={start.rstrip('/')}/", "--separator=\n"]
        command += ["--directory"] if kind == "folder" else ["--multiple"]
    else:
        return None
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        return []  # 取り消し
    return [line for line in result.stdout.splitlines() if line.strip()]


def pick(kind: str, start: str | None) -> dict:
    start_dir = Path(start or Path.home()).expanduser()
    if not start_dir.is_dir():
        start_dir = Path.home()
    if native_picker is not None:
        return {"paths": native_picker(kind, str(start_dir))}
    chosen = _system_picker(kind, str(start_dir))
    if chosen is None:
        return {"unsupported": True}
    return {"paths": chosen}


def reveal(path: str) -> None:
    """結果のフォルダを OS のファイル管理の画面で開く。"""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise ValueError(f"見つかりません: {target}")
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    elif sys.platform == "win32":
        os.startfile(str(target))  # noqa: S606（自分の PC のフォルダを開くだけ）
    else:
        subprocess.Popen(["xdg-open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def app_info() -> dict:
    from tranosuke.recording import RECORDING_MODES
    from tranosuke.transcription import quality_options

    errors: list[str] = []
    models = [{"label": label, **value} for label, value in quality_options(errors).items()]
    from tranosuke.denoise import select_method

    return {"models": models, "model_errors": errors, "recording_modes": RECORDING_MODES,
            "formats": OUTPUT_FORMATS, "tasks": TASKS, "denoise_method": select_method(),
            "home": str(Path.home())}


# --- 書き起こしの修正（IPU.csv を表で直し、解析と書き出しをやり直す）---
# 画面の表で直す列。filename・tier・IPUID は保存のときに付け直す
EDIT_COLUMNS = ("speaker", "startTime", "endTime", "IPU")
# 生成トークン確率がこれより低い文字を、画面で目立たせる
LOW_CONFIDENCE = 0.5


def work_dir(path: str | None, restore: bool = False) -> tuple[Path, bool]:
    """作業用フォルダ（IPU.csv のあるフォルダ）を決める。

    コーパス作成で CSV を出さなかったときは、IPU.csv は隠しフォルダ（.tranosuke/）にある。
    restore=True ならそれを出力フォルダに戻す。戻り値は (フォルダ, 隠しフォルダにあったか)。
    """
    from tranosuke.corpus import HIDDEN_CSV_DIR, restore_csv

    text = str(path or "").strip().strip('"').strip("'")
    if not text:
        raise ValueError("作業用フォルダ（IPU.csv のあるフォルダ）を指定してください")
    folder = Path(text).expanduser()
    if folder.is_file():
        folder = folder.parent
    folder = folder.resolve()
    if folder.name == HIDDEN_CSV_DIR:
        folder = folder.parent
    if not folder.is_dir():
        raise ValueError(f"フォルダが見つかりません: {folder}")
    hidden = (folder / HIDDEN_CSV_DIR / "IPU.csv").is_file() and not (folder / "IPU.csv").is_file()
    if hidden and restore:
        restore_csv(folder)
    return folder, hidden


def read_stats(folder: Path) -> list[dict]:
    """基礎統計量（stats_speakers.csv・stats_summary.csv）を、見出しを日本語にして返す。"""
    import pandas as pd

    from tranosuke.stats import SPEAKER_COLUMNS, SUMMARY_COLUMNS

    tables = []
    for file_name, columns, title in (("stats_speakers.csv", SPEAKER_COLUMNS, "話者ごと"),
                                      ("stats_summary.csv", SUMMARY_COLUMNS, "会話全体")):
        path = folder / file_name
        if not path.is_file():
            continue
        table = pd.read_csv(path, encoding="utf-8_sig")
        rows = [["" if pd.isna(value) else value for value in row] for row in table.itertuples(index=False)]
        tables.append({"title": title, "columns": [columns.get(name, name) for name in table.columns], "rows": rows})
    return tables


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN は空にする


def editing_table(path: str | None) -> dict:
    """直すための表。1 行が 1 つの IPU で、文字ごとの生成トークン確率も付ける。"""
    from tranosuke.editing import CONTEXT_MARGIN_S, load_ipus
    from tranosuke.export import EXPORT_FORMATS

    folder, hidden = work_dir(path, restore=True)
    rows = []
    for item in load_ipus(folder).to_dict("records"):
        try:
            scores = json.loads(item.get("char_confidences") or "null")
        except (TypeError, ValueError):
            scores = None
        rows.append({
            "speaker": str(item["speaker"]),
            "start": _number(item["startTime"]),
            "end": _number(item["endTime"]),
            "text": str(item["IPU"]),
            "confidence": _number(item.get("confidence")),
            "scores": scores if isinstance(scores, list) else None,
        })
    return {"dir": str(folder), "hidden": hidden, "rows": rows, "stats": read_stats(folder),
            "formats": EXPORT_FORMATS, "context_margin": CONTEXT_MARGIN_S, "low_confidence": LOW_CONFIDENCE}


def save_editing(data: dict) -> dict:
    """画面の表を IPU.csv に保存する。redo が真なら、解析のやり直しをキューに入れる。"""
    import pandas as pd

    from tranosuke.editing import save_ipus

    folder, _ = work_dir(data.get("dir"))
    rows = data.get("rows") or []
    if not isinstance(rows, list):
        raise ValueError("表の中身が読めません")
    table = pd.DataFrame(
        [{"speaker": str(row.get("speaker", "")).strip(), "startTime": row.get("start"),
          "endTime": row.get("end"), "IPU": str(row.get("text") or "")} for row in rows],
        columns=list(EDIT_COLUMNS),
    )
    table["filename"] = ""
    ipu_path, backup = save_ipus(folder, table)
    result = {"saved": str(ipu_path), "backup": backup.name if backup else None}
    if data.get("redo"):
        from tranosuke.job_queue import add_job, start_worker

        job = add_job("redo", [str(ipu_path)], {"hide_csv": bool(data.get("hidden"))})
        start_worker()
        result["job"] = job["id"]
    return result


def export_outputs(data: dict) -> dict:
    """作業用フォルダの CSV を、選んだ形式に書き出す。"""
    from tranosuke.corpus import _hide_csv
    from tranosuke.export import EXPORT_FORMATS, export_annotations

    folder, _ = work_dir(data.get("dir"))
    formats = [name for name in data.get("formats", []) if name in EXPORT_FORMATS]
    if not formats:
        raise ValueError("書き出す形式を 1 つ以上選んでください")
    written = export_annotations(folder, formats=formats)
    stats = read_stats(folder)
    if data.get("hidden"):
        _hide_csv(folder, exclude=set(written.values()))
    return {"written": {name: str(path) for name, path in written.items()}, "stats": stats}


def clip_wav(query: dict) -> bytes:
    """選んだ区間の音声（wav）。whole=1 なら、全話者の音声から前後を含めて切り出す。"""
    import io

    import soundfile as sf

    from tranosuke.editing import context_audio, ipu_audio

    def value(name: str, default: str = "") -> str:
        return query.get(name, [default])[0]

    folder, _ = work_dir(value("dir"))
    start, end = float(value("start", "0")), float(value("end", "0"))
    if value("whole") == "1":
        audio, sample_rate = context_audio(folder, start, end)
    else:
        audio, sample_rate = ipu_audio(folder, value("speaker"), start, end)
    buffer = io.BytesIO()
    sf.write(buffer, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def job_options(settings: dict) -> dict:
    """画面の設定を build_corpus の引数にする。"""
    formats = [f for f in settings.get("formats", OUTPUT_FORMATS) if f in OUTPUT_FORMATS]
    if not formats:
        raise ValueError("書き出す形式を 1 つ以上選んでください")
    num = settings.get("num_speakers")
    options = {
        "model_name": settings.get("model_name") or "ruby-subtitle",
        "beam_size": settings.get("beam_size"),
        "recording_mode": settings.get("recording_mode", "auto"),
        "remove_bleed": bool(settings.get("remove_bleed", True)),
        "num_speakers": int(num) if num else None,
        "context": str(settings.get("context") or ""),
        "export_formats": [f for f in formats if f != "csv"],
        "keep_csv": "csv" in formats,
        "use_denoise": bool(settings.get("denoise", False)),
    }
    return options


def add_recordings(recordings: list[list[str]], settings: dict) -> list[dict]:
    """録音（1 つまたは話者ごとの複数のファイル）を、1 件ずつキューのジョブにしてワーカーを起こす。"""
    from tranosuke.job_queue import add_job, start_worker
    from tranosuke.recording import _common_name

    if not recordings:
        raise ValueError("録音を追加してください")
    task = settings.get("task", "corpus")
    if task not in TASKS:
        raise ValueError(f"する処理は {' / '.join(TASKS)} のどれかです（{task}）")
    base = settings.get("output_dir") or ""
    options = job_options(settings) if task == "corpus" else {}
    jobs = []
    for files in recordings:
        paths = [Path(p).expanduser().resolve() for p in files if str(p).strip()]
        if not paths:
            continue
        missing = [str(p) for p in paths if not p.is_file()]
        if missing:
            raise ValueError("ファイルが見つかりません: " + ", ".join(missing))
        name = _common_name(paths) if len(paths) > 1 else paths[0].stem
        # 録音ごとに別のフォルダにする（同じ出力先に何件入れても混ざらない）
        out = Path(base).expanduser().resolve() / name if base else paths[0].parent / name
        if task == "bleed":
            if len(paths) < 2:
                raise ValueError(f"回り込みの除去には、同じ会話を同時に録った 2 本以上のマイクが要ります（{name}）")
            jobs.append(add_job("bleed", [str(p) for p in paths], {"output_dir": str(out)}))
            continue
        if task == "denoise":
            method = settings.get("denoise_method") or "auto"
            jobs.append(add_job("denoise", [str(p) for p in paths],
                                {"output_dir": str(out), "method": None if method == "auto" else method}))
            continue
        job_opts = dict(options, output_dir=str(out))
        if len(paths) > 1 and job_opts["recording_mode"] in ("auto", "mixed", "channels"):
            job_opts["recording_mode"] = "files"
        jobs.append(add_job("corpus", [str(p) for p in paths], job_opts))
    start_worker()
    return jobs


def list_jobs_state() -> dict:
    from tranosuke.job_queue import list_jobs, worker_pid

    return {"jobs": list_jobs(), "worker": worker_pid()}


def run(host: str = "127.0.0.1", port: int = 8770, open_browser: bool = True,
        on_ready: Callable[[ThreadingHTTPServer], None] | None = None,
        on_stop: Callable[[], None] | None = None) -> None:
    from tranosuke.job_queue import clear_finished, remove_job, retry_job

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002 アクセスのログは出さない
            pass

        def json_response(self, data, status=200):
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_bytes(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_static(self, name):
            path = STATIC / name
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                             + ("; charset=utf-8" if path.suffix in {".html", ".js", ".css"} else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def body(self, limit=1024 * 1024):
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= limit:
                raise ValueError("リクエストが大きすぎます")
            return json.loads(self.rfile.read(size) or b"{}")

        def do_GET(self):
            parsed = urlsplit(self.path)
            route, query = parsed.path, parse_qs(parsed.query)
            try:
                if route == "/":
                    self.send_static("index.html")
                elif route.lstrip("/") in STATIC_FILES:
                    self.send_static(route.lstrip("/"))
                elif route == "/api/info":
                    self.json_response(app_info())
                elif route == "/api/browse":
                    self.json_response(browse(query.get("path", [None])[0]))
                elif route == "/api/jobs":
                    self.json_response(list_jobs_state())
                elif route == "/api/editing":
                    self.json_response(editing_table(query.get("dir", [None])[0]))
                elif route == "/api/clip":
                    self.send_bytes(clip_wav(query), "audio/wav")
                else:
                    self.send_error(404)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except (ValueError, TypeError, OSError, KeyError, RuntimeError) as error:
                self.json_response({"error": str(error)}, status=400)

        def do_POST(self):
            # ほかのサイトのページからの書き込みは断る（サーバは 127.0.0.1 だけで待ち受ける）
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in {"same-origin", "none"}:
                self.send_error(403)
                return
            route = urlsplit(self.path).path
            try:
                # 直した表（IPU 数千件）を受け取れるように、修正の画面だけ上限を上げる
                data = self.body(16 * 1024 * 1024 if route.startswith("/api/editing") else 1024 * 1024)
                if route == "/api/check":
                    self.json_response({"files": check_paths(data.get("paths", []))})
                elif route == "/api/pick":
                    self.json_response(pick(data.get("kind", "files"), data.get("start")))
                elif route == "/api/jobs":
                    jobs = add_recordings(data.get("recordings", []), data.get("settings", {}))
                    self.json_response({"added": [job["id"] for job in jobs]})
                elif route == "/api/jobs/remove":
                    for job_id in data.get("ids", []):
                        remove_job(job_id)
                    self.json_response({"ok": True})
                elif route == "/api/jobs/retry":
                    from tranosuke.job_queue import start_worker

                    for job_id in data.get("ids", []):
                        retry_job(job_id)
                    start_worker()
                    self.json_response({"ok": True})
                elif route == "/api/jobs/clear":
                    self.json_response({"removed": clear_finished()})
                elif route == "/api/editing/save":
                    self.json_response(save_editing(data))
                elif route == "/api/editing/export":
                    self.json_response(export_outputs(data))
                elif route == "/api/reveal":
                    reveal(data["path"])
                    self.json_response({"ok": True})
                elif route == "/api/shutdown":
                    self.json_response({"stopping": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                else:
                    self.send_error(404)
            except (ValueError, TypeError, KeyError, OSError, RuntimeError, json.JSONDecodeError) as error:
                self.json_response({"error": str(error)}, status=400)

    server = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"とらのすけ: {url}", flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    if on_ready:
        on_ready(server)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if on_stop:
            on_stop()


def main(argv: list[str] | None = None, **kwargs) -> None:
    parser = argparse.ArgumentParser(prog="tranosuke app", description="とらのすけの画面を開く")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    args = parser.parse_args(argv)
    from tranosuke.config import initialize_app

    initialize_app()
    run(args.host, args.port, open_browser=not args.no_browser and kwargs.pop("open_browser", True), **kwargs)


if __name__ == "__main__":
    main()
