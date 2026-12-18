"""ソースから、とらのすけの画面をブラウザで開く: python app.py

入れた版では `tranosuke app`（ブラウザ）か `tranosuke-app`（窓）を使う。
"""
import argparse

from tranosuke.web.server import main

if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="tranosuke")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    args = parser.parse_args()
    main(["--host", args.host, "--port", str(args.port)] + (["--no-browser"] if args.no_browser else []))
