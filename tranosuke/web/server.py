"""とらのすけの画面（ブラウザで開くローカルのサーバ）。

PANDA・CAMO・EAGLE と同じ作り: Python 標準の HTTP サーバが static/ の画面と API を出し、重い処理は
別のプロセス（tranosuke.job）が 1 件ずつ行う。処理中は次の処理を始められず、とらのすけを終了すると処理も止める。
サーバは既定で 127.0.0.1 だけで待ち受ける。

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
STATIC_FILES = {"index.html", "app.js", "icons.js", "style.css", "tranosuke-icon.png",
                "tranosuke-favicon.png", "tranosuke-working.gif"}
# 一覧に出すメディアファイルの拡張子（ffmpeg で読めるもの）
MEDIA_SUFFIXES = {
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff",
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".mts", ".mpg", ".mpeg",
}
# 一覧で選べる表のファイル（IPU.csv・morpheme.csv・word.csv など）
TABLE_SUFFIXES = {".csv"}
# 画面で選べる書き出しの形式（CSV は作業用のデータそのもの）
OUTPUT_FORMATS = ("csv", "eaf")


def ui_export_formats() -> dict:
    """画面で選べる書き出しの形式。"""
    from tranosuke.export import EXPORT_FORMATS

    return dict(EXPORT_FORMATS)
# 画面で選べる処理（tranosuke.job.JOB_TASKS のうち、直した書き起こしの反映 redo 以外）
TASKS = ("corpus", "convert", "bleed", "denoise", "transcribe", "normalize", "morph", "align", "luu", "export",
         "anonymize", "check_model")

# デスクトップアプリ（pywebview）では、OS のファイル選択の窓をこれで開く（desktop.py が設定する）。
# 引数は (選ぶもの "files" か "folder", 最初に開くフォルダ)、戻り値は選んだパスのリスト（取り消しなら空）。
native_picker: Callable[[str, str], list[str]] | None = None


def _suffixes(kind: str) -> set[str]:
    return TABLE_SUFFIXES if kind == "csv" else MEDIA_SUFFIXES


def _media_files(folder: Path, kind: str = "media") -> list[Path]:
    suffixes = _suffixes(kind)
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in suffixes and not p.name.startswith("."))


def browse(path: str | None, kind: str = "media") -> dict:
    """画面の中のファイル一覧に出すもの: フォルダと、kind（media: 音声・動画、csv: 表）のファイル。"""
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
        "files": [] if kind == "folder" else
        [{"name": p.name, "path": str(p), "size": p.stat().st_size} for p in _media_files(folder, kind)],
    }


def check_paths(paths: list[str], kind: str = "media") -> list[dict]:
    """書き込まれたパスを確かめる。フォルダならその中のファイル（kind の種類）に広げる。"""
    suffixes = _suffixes(kind)
    found = []
    for raw in paths:
        text = str(raw).strip().strip('"').strip("'")
        if not text:
            continue
        path = Path(text).expanduser()
        if path.is_dir():
            found += [{"path": str(p.resolve()), "name": p.name, "ok": True} for p in _media_files(path, kind)]
        else:
            found.append({"path": str(path.resolve()) if path.exists() else text, "name": path.name,
                          "ok": path.is_file() and path.suffix.lower() in suffixes})
    return found


def _system_picker(kind: str, start: str) -> list[str] | None:
    """ブラウザで開いているときの OS のファイル選択（macOS は Finder、Linux は zenity）。使えなければ None。"""
    if sys.platform == "darwin" and shutil.which("osascript"):
        if kind == "folder":
            script = ['on run argv', 'set chosen to choose folder default location (POSIX file (item 1 of argv))',
                      'return POSIX path of chosen', 'end run']
        elif kind == "file":
            script = ['on run argv', 'set chosen to choose file default location (POSIX file (item 1 of argv))',
                      'return POSIX path of chosen', 'end run']
        else:
            script = ['on run argv',
                      'set chosen to choose file default location (POSIX file (item 1 of argv)) with multiple selections allowed',
                      'set out to ""', 'repeat with f in chosen', 'set out to out & POSIX path of f & linefeed', 'end repeat',
                      'return out', 'end run']
        command = ["osascript"] + [part for line in script for part in ("-e", line)] + [start]
    elif sys.platform.startswith("linux") and shutil.which("zenity") and os.environ.get("DISPLAY"):
        command = ["zenity", "--file-selection", f"--filename={start.rstrip('/')}/", "--separator=\n"]
        command += ["--directory"] if kind == "folder" else ["--multiple"] if kind == "files" else []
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
            "formats": OUTPUT_FORMATS, "export_formats": ui_export_formats(), "tasks": TASKS,
            "denoise_method": select_method(), "home": str(Path.home())}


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


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN は空にする


def editing_table(path: str | None) -> dict:
    """直すための表。1 行が 1 つの IPU で、文字ごとの生成トークン確率も付ける。"""
    from tranosuke.editing import CONTEXT_MARGIN_S, load_ipus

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
    return {"dir": str(folder), "hidden": hidden, "rows": rows,
            "formats": ui_export_formats(), "context_margin": CONTEXT_MARGIN_S, "low_confidence": LOW_CONFIDENCE}


def save_editing(data: dict) -> dict:
    """画面の表を IPU.csv に保存する。redo が真なら、解析のやり直しを始める。"""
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
        _check_alignment_ready("redo")
        from tranosuke.job import start_job

        job = start_job("redo", [str(ipu_path)], {"hide_csv": bool(data.get("hidden"))}, name=folder.name)
        result["job"] = job["id"]
    return result


def export_outputs(data: dict) -> dict:
    """作業用フォルダの CSV を、選んだ形式に書き出す。"""
    from tranosuke.corpus import _hide_csv
    from tranosuke.export import export_annotations

    folder, _ = work_dir(data.get("dir"))
    formats = [name for name in data.get("formats", []) if name in ui_export_formats()]
    if not formats:
        raise ValueError("書き出す形式を 1 つ以上選んでください")
    written = export_annotations(folder, formats=formats)
    if data.get("hidden"):
        _hide_csv(folder)
    return {"written": {name: str(path) for name, path in written.items()}}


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


def _paths(values, label: str, *, at_least: int = 1) -> list[str]:
    """画面から来たパス（1 つか、リスト）を確かめて、絶対パスのリストにする。"""
    items = values if isinstance(values, list) else [values]
    paths = [Path(str(p).strip()).expanduser().resolve() for p in items if p and str(p).strip()]
    if len(paths) < at_least:
        raise ValueError(f"{label}を入れてください" if at_least == 1 else f"{label}を {at_least} 本以上入れてください")
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise ValueError("見つかりません: " + ", ".join(missing))
    return [str(p) for p in paths]


def _recording_name(paths: list[str]) -> str:
    from tranosuke.recording import _common_name

    return _common_name([Path(p) for p in paths]) if len(paths) > 1 else Path(paths[0]).stem


def _named_output(settings: dict, paths: list[str]) -> str:
    """出力先の中に「録音の名前」のフォルダ（出力先が空なら、入力と同じフォルダの中）。"""
    base = str(settings.get("output_dir") or "").strip()
    name = _recording_name(paths)
    return str(Path(base).expanduser().resolve() / name if base else Path(paths[0]).parent / name)


def _plain_output(settings: dict) -> str | None:
    """出力先（空なら None: 入力と同じフォルダ）。"""
    base = str(settings.get("output_dir") or "").strip()
    return str(Path(base).expanduser().resolve()) if base else None


def _transcription_options(settings: dict, media: list[str]) -> dict:
    num = settings.get("num_speakers")
    mode = settings.get("recording_mode", "auto")
    if len(media) > 1 and mode in ("auto", "mixed", "channels"):
        mode = "files"  # 話者ごとのファイルが 2 本以上なら、いつも「話者ごとのファイル」
    return {
        "model_name": settings.get("model_name") or "ruby-subtitle",
        "beam_size": settings.get("beam_size"),
        "recording_mode": mode,
        "remove_bleed": bool(settings.get("remove_bleed", True)),
        "num_speakers": int(num) if num else None,
        "context": str(settings.get("context") or ""),
    }


def _check_alignment_ready(task: str) -> None:
    """アラインメントをする処理は、始める前に pydomino があるか確かめる（コーパス作成の途中で止まらないように）。"""
    if task in ("corpus", "align", "redo"):
        from tranosuke.alignment import pydomino_problem

        problem = pydomino_problem()
        if problem:
            raise ValueError(problem)


def start_task(task: str, inputs: dict, settings: dict) -> dict:
    """画面で選んだ処理を始める。inputs は入れたもの（media: 音声・動画のリスト、ipu・morpheme・word: CSV、
    folder: 作業用フォルダ、model: モデルのフォルダ）。"""
    from tranosuke.job import start_job

    if task not in TASKS:
        raise ValueError(f"する処理は {' / '.join(TASKS)} のどれかです（{task}）")
    _check_alignment_ready(task)
    media_label = "会話の音声や動画"
    if task in ("corpus", "transcribe"):
        media = _paths(inputs.get("media"), media_label)
        options = _transcription_options(settings, media)
        if task == "corpus":
            options = dict(job_options(settings), recording_mode=options["recording_mode"])
        return start_job(task, media, dict(options, output_dir=_named_output(settings, media)),
                         name=_recording_name(media))
    if task == "convert":
        media = _paths(inputs.get("media"), "音声や動画")
        return start_job(task, media, {"output_dir": _plain_output(settings),
                                       "split_channels": bool(settings.get("split_channels", True))},
                         name=_recording_name(media))
    if task == "bleed":
        media = _paths(inputs.get("media"), "同じ会話を同時に録った話者ごとのファイル", at_least=2)
        return start_job(task, media, {"output_dir": _named_output(settings, media)}, name=_recording_name(media))
    if task == "denoise":
        media = _paths(inputs.get("media"), "音声や動画")
        method = settings.get("denoise_method") or "auto"
        return start_job(task, media, {"output_dir": _named_output(settings, media),
                                       "method": None if method == "auto" else method}, name=_recording_name(media))
    if task in ("normalize", "morph"):
        ipu = _paths(inputs.get("ipu"), "IPU.csv")
        options = {"min_ipu_ms": int(settings.get("min_ipu_ms") or 100)} if task == "normalize" else \
            {"output_dir": _plain_output(settings)}
        return start_job(task, ipu, options, name=Path(ipu[0]).parent.name)
    if task == "align":
        ipu = _paths(inputs.get("ipu"), "IPU.csv")
        media = _paths(inputs.get("media"), media_label)
        morpheme = _paths(inputs.get("morpheme"), "morpheme.csv", at_least=0)
        options = {"ipu": ipu[0], "morpheme": morpheme[0] if morpheme else None, "audio": media,
                   "output_dir": _plain_output(settings)}
        return start_job(task, ipu + morpheme + media, options, name=Path(ipu[0]).parent.name)
    if task == "luu":
        word = _paths(inputs.get("word"), "word.csv")
        return start_job(task, word, {"output_dir": _plain_output(settings)}, name=Path(word[0]).parent.name)
    if task == "export":
        folder = _paths(inputs.get("folder"), "作業用フォルダ")
        formats = [name for name in settings.get("export_formats", []) if name in ui_export_formats()]
        if not formats:
            raise ValueError("書き出す形式を 1 つ以上選んでください")
        return start_job(task, folder, {"formats": formats}, name=Path(folder[0]).name)
    if task == "anonymize":
        folder = _paths(inputs.get("folder"), "作業用フォルダ")
        selected = [str(key) for key in settings.get("selected", []) if str(key).strip()]
        spans = [{"start": span.get("start"), "end": span.get("end"), "targets": list(span.get("targets") or [])}
                 for span in settings.get("spans", []) if isinstance(span, dict)]
        if not selected and not spans:
            raise ValueError("伏せる語か区間を 1 つ以上指定してください")
        return start_job(task, folder, {"selected": selected, "spans": spans}, name=Path(folder[0]).name)
    # check_model
    model = _paths(inputs.get("model"), "モデルのフォルダ")
    media = _paths(inputs.get("media"), media_label, at_least=0)
    return start_job(task, model + media, {"model": model[0], "audio": media}, name=Path(model[0]).name)


def anonymize_candidates(path: str | None, all_words: bool) -> dict:
    """伏せ字の画面に出すもの: 候補の語（辞書で固有名詞と判定した語。all_words なら全部の語）と、
    聞いて区間を決めるための音声（1 人 1 マイクなら話者ごと）。"""
    import soundfile as sf

    from tranosuke.anonymize import audio_sources, review_words

    folder, _ = work_dir(path, restore=True)
    audio = [{"key": key, "label": label, "name": wav.name, "duration": sf.info(str(wav)).duration}
             for key, label, wav in audio_sources(folder)]
    words = review_words(folder, all_words=all_words)
    return {"dir": str(folder), "exists": (folder / "anonymized").exists(), "audio": audio,
            "words": [{"key": w.key, "start": w.start, "end": w.end, "text": w.text, "proper": w.proper_noun}
                      for w in words]}


def anonymize_audio_path(path: str | None, key: str) -> Path:
    """伏せ字の画面で聞く音声のファイル（作業用フォルダの音声だけを出す）。"""
    from tranosuke.anonymize import audio_sources

    folder, _ = work_dir(path)
    for source_key, _, wav in audio_sources(folder):
        if source_key == key:
            return wav
    raise ValueError(f"音声 {key} はありません")


def _byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Range ヘッダ（bytes=開始-終了）を (開始, 終了) にする。なければ None。"""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    first, _, last = header[6:].partition("-")
    if first:
        start, end = int(first), int(last) if last else size - 1
    else:  # bytes=-N（最後の N バイト）
        start, end = max(0, size - int(last)), size - 1
    if start > end or start >= size:
        raise ValueError("範囲がファイルの外です")
    return start, min(end, size - 1)


def job_state() -> dict:
    from tranosuke.job import current_job

    return {"job": current_job()}


def run(host: str = "127.0.0.1", port: int = 8770, open_browser: bool = True,
        on_ready: Callable[[ThreadingHTTPServer], None] | None = None,
        on_stop: Callable[[], None] | None = None) -> None:
    from tranosuke.job import cancel_job, forget_finished_job

    # 開き直したときは、前に終わった処理を出さない
    forget_finished_job()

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

        def send_file(self, path: Path, content_type: str):
            """ファイルを送る。Range があれば、その部分だけ（音声の途中から聞けるように）。"""
            size = path.stat().st_size
            try:
                part = _byte_range(self.headers.get("Range"), size)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            start, end = part or (0, size - 1)
            self.send_response(206 if part else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if part:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(path, "rb") as file:
                file.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = file.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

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
                    self.json_response(browse(query.get("path", [None])[0], query.get("kind", ["media"])[0]))
                elif route == "/api/anonymize":
                    self.json_response(anonymize_candidates(query.get("dir", [None])[0],
                                                            query.get("all", ["0"])[0] == "1"))
                elif route == "/api/job":
                    self.json_response(job_state())
                elif route == "/api/editing":
                    self.json_response(editing_table(query.get("dir", [None])[0]))
                elif route == "/api/clip":
                    self.send_bytes(clip_wav(query), "audio/wav")
                elif route == "/api/anonymize/audio":
                    self.send_file(anonymize_audio_path(query.get("dir", [None])[0], query.get("key", [""])[0]),
                                   "audio/wav")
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
                    self.json_response({"files": check_paths(data.get("paths", []), data.get("kind", "media"))})
                elif route == "/api/pick":
                    self.json_response(pick(data.get("kind", "files"), data.get("start")))
                elif route == "/api/job":
                    self.json_response({"job": start_task(data.get("task", "corpus"), data.get("inputs", {}),
                                                          data.get("settings", {}))})
                elif route == "/api/job/cancel":
                    self.json_response({"job": cancel_job()})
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
    url = f"http://{host}:{server.server_address[1]}"
    print(url, flush=True)  # PANDA・CAMO と同じく、URL だけを出す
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
        # とらのすけを終了するときは、処理も止める
        cancel_job()
        if on_stop:
            on_stop()


def prepare() -> None:
    """辞書・音素モデル・ffmpeg を先に落としておく。落とせなくても画面は開く。

    配布元につながらないときに起動ごと止めない（処理を始めるときに、もう一度落とす）。
    """
    from tranosuke.config import initialize_app

    try:
        initialize_app()
    except Exception as error:  # ネットワークの誤りなど。理由だけを 1 行で出す
        print(f"辞書・モデルを用意できませんでした（処理を始めるときに、もう一度試します）: {type(error).__name__}: {error}",
              file=sys.stderr, flush=True)


def main(argv: list[str] | None = None, open_browser: bool = True, on_ready=None, on_stop=None) -> None:
    from tranosuke.config import default_data_dir

    parser = argparse.ArgumentParser(prog="tranosuke app", description="とらのすけの画面を開く")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--data-dir", type=Path,
                        help=f"辞書・モデル・処理の記録を置くフォルダ（既定: {default_data_dir()}。TRANOSUKE_HOME でも変えられる）")
    parser.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    args = parser.parse_args(argv)
    if args.data_dir:
        # 処理は別のプロセスで動くので、環境変数で渡す
        os.environ["TRANOSUKE_HOME"] = str(args.data_dir.expanduser().resolve())
    prepare()
    run(args.host, args.port, open_browser=open_browser and not args.no_browser, on_ready=on_ready, on_stop=on_stop)


if __name__ == "__main__":
    main()
