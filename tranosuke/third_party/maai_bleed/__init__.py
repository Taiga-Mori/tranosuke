"""マイクの回り込み（ほかの人の声が自分のマイクに入ること）を取り除く。

MaAI（https://github.com/MaAI-Kyoto/MaAI、MIT License）の bleed のオフライン版を取り込んだもの。
1人1マイクで同時に録った N 本（N >= 2）のマイクについて、ほかのマイクを参照信号にして
回り込みを取り除く（線形のエコーキャンセラ 2 回 ＋ 残りの抑圧）。重なって話している区間でも本人の声を残す。
"""
from .offline import DEFAULTS, process_session  # noqa: F401
