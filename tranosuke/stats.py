"""書き起こしの基礎統計量（話者ごとの発話量・発話速度と、会話全体の発話・沈黙・重なりの時間）。

作業用フォルダの IPU.csv（必須）と mora.csv（あれば発話速度を出す）を使う。
- stats_speakers.csv: 話者ごとの値
- stats_summary.csv: 会話全体の値
"""

import json
from pathlib import Path

import pandas as pd
import soundfile as sf

SPEAKER_COLUMNS = {
    "speaker": "話者",
    "n_ipus": "IPU の数",
    "n_untranscribed": "そのうち書き起こしが空の IPU の数",
    "speech_s": "発話時間の合計（秒）",
    "speech_ratio": "音声全体に対する発話時間の割合",
    "mean_ipu_s": "IPU の長さの平均（秒）",
    "median_ipu_s": "IPU の長さの中央値（秒）",
    "max_ipu_s": "IPU の長さの最大（秒）",
    "n_chars": "書き起こしの文字数",
    "n_moras": "モーラ数（mora.csv があるとき）",
    "moras_per_s": "発話速度（モーラ数 ÷ 発話時間、モーラ/秒）",
}
SUMMARY_COLUMNS = {
    "duration_s": "音声の長さ（秒）",
    "n_speakers": "話者数",
    "n_ipus": "IPU の数",
    "n_untranscribed": "そのうち書き起こしが空の IPU の数",
    "voiced_s": "誰かが話している時間（秒）",
    "silence_s": "誰も話していない時間（秒）",
    "overlap_s": "2 人以上が同時に話している時間（秒）",
    "overlap_ratio": "誰かが話している時間に対する、重なりの割合",
}


def _union_length(intervals: list[tuple[float, float]]) -> float:
    total, current_start, current_end = 0.0, None, None
    for start, end in sorted(intervals):
        if current_end is None or start > current_end:
            if current_end is not None:
                total += current_end - current_start
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    if current_end is not None:
        total += current_end - current_start
    return total


def _overlap_length(intervals_by_speaker: dict[str, list[tuple[float, float]]]) -> float:
    """2 人以上が同時に話している時間（同じ話者の区間どうしの重なりは数えない）。"""
    events = []
    for intervals in intervals_by_speaker.values():
        merged = []
        for start, end in sorted(intervals):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        for start, end in merged:
            events += [(start, 1), (end, -1)]
    events.sort(key=lambda event: (event[0], event[1]))
    total, active, previous = 0.0, 0, None
    for time, change in events:
        if previous is not None and active >= 2:
            total += time - previous
        active += change
        previous = time
    return total


def _audio_duration(output_dir: Path, df_ipu: pd.DataFrame) -> float:
    info_path = output_dir / "recording.json"
    if info_path.exists():
        mixed = Path(json.loads(info_path.read_text(encoding="utf-8"))["mixed_wav"])
        if mixed.exists():
            return float(sf.info(str(mixed)).duration)
    return float(df_ipu["endTime"].max()) if not df_ipu.empty else 0.0


def compute_stats(df_ipu: pd.DataFrame, df_mora: pd.DataFrame | None = None, duration_s: float | None = None):
    """(話者ごとの表, 全体の表) を返す。"""
    df_ipu = df_ipu.copy()
    df_ipu["speaker"] = df_ipu["speaker"].astype(str)
    df_ipu["length"] = df_ipu["endTime"].astype(float) - df_ipu["startTime"].astype(float)
    if duration_s is None:
        duration_s = float(df_ipu["endTime"].max()) if not df_ipu.empty else 0.0
    intervals = {
        speaker: list(zip(group["startTime"].astype(float), group["endTime"].astype(float)))
        for speaker, group in df_ipu.groupby("speaker")
    }
    moras = df_mora["speaker"].astype(str).value_counts() if df_mora is not None and not df_mora.empty else None

    def _count_untranscribed(rows: pd.DataFrame) -> int:
        """中身が空の IPU の数（相手の発話に埋もれて書き起こせなかった区間）。"""
        return int((rows["IPU"].fillna("").astype(str).str.strip() == "").sum())

    rows = []
    for speaker, group in df_ipu.groupby("speaker"):
        speech = _union_length(intervals[speaker])
        n_moras = int(moras.get(speaker, 0)) if moras is not None else None
        rows.append(
            {
                "speaker": speaker,
                "n_ipus": len(group),
                "n_untranscribed": _count_untranscribed(group),
                "speech_s": round(speech, 3),
                "speech_ratio": round(speech / duration_s, 4) if duration_s else None,
                "mean_ipu_s": round(group["length"].mean(), 3),
                "median_ipu_s": round(group["length"].median(), 3),
                "max_ipu_s": round(group["length"].max(), 3),
                "n_chars": int(group["IPU"].fillna("").astype(str).str.len().sum()),
                "n_moras": n_moras,
                "moras_per_s": round(n_moras / speech, 2) if n_moras is not None and speech > 0 else None,
            }
        )
    voiced = _union_length([interval for values in intervals.values() for interval in values])
    overlap = _overlap_length(intervals)
    summary = {
        "duration_s": round(duration_s, 3),
        "n_speakers": len(intervals),
        "n_ipus": len(df_ipu),
        "n_untranscribed": _count_untranscribed(df_ipu),
        "voiced_s": round(voiced, 3),
        "silence_s": round(max(duration_s - voiced, 0.0), 3),
        "overlap_s": round(overlap, 3),
        "overlap_ratio": round(overlap / voiced, 4) if voiced else None,
    }
    return pd.DataFrame(rows, columns=list(SPEAKER_COLUMNS)), pd.DataFrame([summary], columns=list(SUMMARY_COLUMNS))


def write_stats(output_dir: str | Path) -> dict[str, Path]:
    """作業用フォルダの IPU.csv（と mora.csv）から統計量を計算し、stats_speakers.csv と stats_summary.csv に書く。"""
    output_dir = Path(output_dir).expanduser().resolve()
    ipu_path = output_dir / "IPU.csv"
    if not ipu_path.exists():
        raise FileNotFoundError(f"{output_dir} に IPU.csv がありません")
    df_ipu = pd.read_csv(ipu_path, encoding="utf-8_sig")
    mora_path = output_dir / "mora.csv"
    df_mora = pd.read_csv(mora_path, encoding="utf-8_sig") if mora_path.exists() else None
    speakers, summary = compute_stats(df_ipu, df_mora, _audio_duration(output_dir, df_ipu))
    paths = {"stats_speakers": output_dir / "stats_speakers.csv", "stats_summary": output_dir / "stats_summary.csv"}
    speakers.to_csv(paths["stats_speakers"], index=False, encoding="utf-8_sig")
    summary.to_csv(paths["stats_summary"], index=False, encoding="utf-8_sig")
    return paths
