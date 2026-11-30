import argparse
import sys
from pathlib import Path

import streamlit.web.cli as stcli


def streamlit_run() -> None:
    if "--queue-worker" in sys.argv[1:]:
        # GUI の「キュー」画面から、固めたアプリ本体をキューのワーカーとして起動したとき
        from tranosuke.config import initialize_app
        from tranosuke.job_queue import run_queue

        initialize_app()
        run_queue()
        sys.exit(0)

    parser = argparse.ArgumentParser(prog="tranosuke")
    parser.add_argument("--port", type=int, default=None, help="GUIのポート番号（省略時は8501から空いているポートを自動で使用）")
    args = parser.parse_args()

    src = str(Path(__file__).resolve().parent / "tranosuke" / "gui.py")
    sys.argv = ["streamlit", "run", src, "--global.developmentMode=false"]
    if args.port is not None:
        sys.argv.append(f"--server.port={args.port}")
    sys.exit(stcli.main())


if __name__ == "__main__":
    streamlit_run()
