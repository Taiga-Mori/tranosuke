"""とらのすけをデスクトップアプリとして開く（ローカルのサーバを pywebview の窓に出す。PANDA の desktop.py と同じ作り）。

`tranosuke-app` で起動する（pywebview が要る: uv sync --extra desktop など）。窓を閉じるとサーバも止まり、
画面の終了ボタンを押すと窓も閉じる。どちらで閉じても、処理中のものは止める。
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


def main() -> None:
    multiprocessing.freeze_support()
    import webview

    from tranosuke.config import get_app_paths, initialize_app
    from tranosuke.web import server

    initialize_app()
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
