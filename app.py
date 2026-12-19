"""ソースから、とらのすけを動かす: python app.py

辞書・モデル・処理の記録は、この取ってきたフォルダの .work/ に置き、ブラウザは開かない
（表示された URL を開く）。入れた版では `tranosuke app`（ブラウザ）か `tranosuke-app`（窓）を使う。
"""
import os
from pathlib import Path

os.environ.setdefault("TRANOSUKE_HOME", str(Path(__file__).resolve().parent / ".work"))

from tranosuke.web.server import main  # noqa: E402

if __name__ == "__main__":
    main(open_browser=False)
