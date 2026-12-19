"""とらのすけをデスクトップアプリとして開く（ローカルのサーバを pywebview の窓に出す。PANDA の desktop.py と同じ作り）。

`tranosuke-app`（pip install "tranosuke[desktop]"）か、固めた とらのすけ.app・tranosuke.exe で起動する。
窓を閉じるとサーバも止まり、画面の終了ボタンを押すと窓も閉じる。どちらで閉じても、処理中のものは止める。
`--serve [tranosuke app のオプション]` は窓を開かずにサーバだけ、`--self-test FILE` は固めたアプリを確かめる。
固めたアプリでは、画面から始めた処理（--run-job）とアラインメント（--alignment-worker）も同じ本体で動かす。
"""
import multiprocessing
import os
import socket
import sys
import threading
import urllib.request


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_until_serving(url: str, timeout: float = 60) -> bool:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _unblock_bundled_dlls() -> None:
    """固めたアプリの .NET の DLL から「インターネットから落とした」印を外す（Windows）。

    落とした zip の印（Zone.Identifier）は展開したファイル全部に付き、.NET Framework はその DLL を読まない
    （pywebview が "Failed to resolve Python.Runtime.Loader.Initialize" で落ちる）。アプリ自身のファイルだけを触る。
    """
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    bundle = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    for package in ("pythonnet", "clr_loader", "webview"):
        for folder, _, names in os.walk(os.path.join(bundle, package)):
            for name in names:
                if name.lower().endswith(".dll"):
                    try:
                        os.remove(os.path.join(folder, name) + ":Zone.Identifier")
                    except OSError:
                        pass  # 印がない、または変えられない


def self_test(report: str) -> None:
    """固めたアプリに要るものがそろっているかを、窓を開かずに確かめる。

    結果を JSON で report に書き（Windows の固めたアプリには標準出力がない）、全部通れば 0 で終わる。
    辞書（UniDic）・音素モデル・ffmpeg は初めて起動したときに落とすので、ここでは確かめない。
    """
    import json
    import subprocess

    results = {}

    def check(name, action):
        try:
            results[name] = {"ok": True, "detail": action()}
        except Exception as error:  # 失敗しても、残りを確かめ続ける
            results[name] = {"ok": False, "detail": f"{type(error).__name__}: {error}"}

    def torch_ops():
        import torch
        import torchaudio

        cuda = f"CUDA {torch.version.cuda}" if torch.version.cuda else "no CUDA"
        return f"torch {torch.__version__} ({cuda}), torchaudio {torchaudio.__version__}, {torch.ones(2).sum().item()}"

    def asr_imports():
        import ctranslate2
        import faster_whisper
        import qwen_asr  # noqa: F401
        return f"faster-whisper {faster_whisper.__version__}, ctranslate2 {ctranslate2.__version__}"

    def diarization_import():
        import importlib
        import pyannote.audio
        # 話者のモデルは、チェックポイントに書かれた名前から import される（固めたときに漏れやすい）
        for module, name in [("pyannote.audio.models.embedding", "WeSpeakerResNet34"),
                             ("pyannote.audio.models.segmentation", "PyanNet")]:
            getattr(importlib.import_module(module), name)
        from tranosuke.diarization import load_diarization_pipeline  # noqa: F401
        return pyannote.audio.__version__

    def mecab_import():
        import MeCab
        return MeCab.__name__

    def pydomino_worker():
        # 固めたアプリ自身を --alignment-worker で起動し、pydomino を読み込めるか（使えなければ usage で 2）
        from tranosuke.alignment import pydomino_problem

        problem = pydomino_problem()
        if problem:
            raise RuntimeError(problem)
        command = [sys.executable, "--alignment-worker", "--check"] if getattr(sys, "frozen", False) else \
            [sys.executable, "-c", "import pydomino; pydomino.Aligner"]
        output = subprocess.run(command, capture_output=True, text=True, timeout=120)
        if output.returncode != 0:
            raise RuntimeError(output.stderr.strip()[-500:] or f"exit {output.returncode}")
        return "pydomino.Aligner available"

    def web_interface():
        from tranosuke.web.server import STATIC, STATIC_FILES
        missing = sorted(name for name in STATIC_FILES if not (STATIC / name).is_file())
        if missing:
            raise FileNotFoundError(", ".join(missing))
        return "static files present"

    def window_toolkit():
        import webview
        return webview.__name__

    for name, action in [("torch", torch_ops), ("asr", asr_imports), ("diarization", diarization_import),
                         ("mecab", mecab_import), ("pydomino", pydomino_worker),
                         ("web interface", web_interface), ("pywebview", window_toolkit)]:
        check(name, action)
    passed = all(item["ok"] for item in results.values())
    with open(report, "w", encoding="utf-8") as stream:
        json.dump({"ok": passed, "checks": results}, stream, indent=2, ensure_ascii=False)
    raise SystemExit(0 if passed else 1)


def main() -> None:
    multiprocessing.freeze_support()  # 固めたアプリの子プロセスはここから始まる
    arguments = sys.argv[1:]
    if "--run-job" in arguments:
        # 画面から始めた処理（tranosuke.job.start_job が --run-job <job.json> を付けて起動する）
        from tranosuke.job import run_job_file

        sys.exit(run_job_file(arguments[arguments.index("--run-job") + 1]))
    if "--alignment-worker" in arguments:
        # 音素アラインメントの別プロセス（tranosuke.alignment が起動する）
        from tranosuke import alignment_worker

        target = arguments[arguments.index("--alignment-worker") + 1]
        if target == "--check":
            import pydomino
            pydomino.Aligner  # noqa: B018 読み込めるかだけ
            sys.exit(0)
        sys.exit(alignment_worker.serve(target))
    if "--self-test" in arguments:
        self_test(arguments[arguments.index("--self-test") + 1])
    if "--serve" in arguments:
        # 窓を開かずにサーバだけ（ほかの PC から試すとき・CI）。tranosuke app と同じオプション
        from tranosuke.web import server

        server.main([value for value in arguments if value != "--serve"], open_browser=False)
        return
    _unblock_bundled_dlls()  # pywebview が .NET を読む前に（Windows）
    import webview

    from tranosuke.config import get_app_paths
    from tranosuke.web import server

    server.prepare()
    port = _free_port()
    url = f"http://127.0.0.1:{port}/"
    state = {"server": None, "window": None, "closing": False}
    started = threading.Event()

    def on_ready(httpd):
        state["server"] = httpd
        started.set()

    def on_stop():
        # 画面の終了ボタンでサーバが止まった: 窓も閉じる
        if state["window"] is not None and not state["closing"]:
            state["window"].destroy()

    def native_picker(kind: str, start: str) -> list[str]:
        # pywebview 5 以降は FileDialog.OPEN / FOLDER、それより前は OPEN_DIALOG / FOLDER_DIALOG
        dialogs = getattr(webview, "FileDialog", None)
        if kind == "folder":
            dialog = dialogs.FOLDER if dialogs else webview.FOLDER_DIALOG
            chosen = state["window"].create_file_dialog(dialog, directory=start)
        else:
            dialog = dialogs.OPEN if dialogs else webview.OPEN_DIALOG
            chosen = state["window"].create_file_dialog(dialog, directory=start, allow_multiple=kind == "files")
        return list(chosen or [])

    server.native_picker = native_picker
    thread = threading.Thread(target=server.run, daemon=True,
                              kwargs=dict(port=port, open_browser=False, on_ready=on_ready, on_stop=on_stop))
    thread.start()
    if not started.wait(120) or not _wait_until_serving(url):
        raise SystemExit("とらのすけのサーバを起動できませんでした")

    window = webview.create_window("とらのすけ", url, width=1280, height=840, min_size=(900, 600))
    state["window"] = window

    def closing():
        state["closing"] = True

    window.events.closed += closing
    icon = os.path.join(os.path.dirname(__file__), "static", "tranosuke-icon.png")
    # 画面の設定（並べた録音・選んだ設定）を、次に開いたときにも残す
    storage = str(get_app_paths().cache_dir / "webview")
    try:
        webview.start(private_mode=False, storage_path=storage, icon=icon)
    except TypeError:  # icon を受け取らない古い pywebview
        webview.start(private_mode=False, storage_path=storage)

    state["closing"] = True
    if state["server"] is not None:
        threading.Thread(target=state["server"].shutdown, daemon=True).start()
        # サーバは止まるときに処理のプロセスも止める（止まるまで最大 10 秒ほど待つ）
        thread.join(15)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
