"""書き起こし（IPU.csv）を確かめて直し、形態素解析・アラインメント・書き出しをやり直す。"""

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf

from tranosuke.utils import float_to_timecode, timecode_integer_digits

IPU_COLUMNS = ["filename", "speaker", "tier", "IPUID", "startTime", "endTime", "IPU"]
# 区間の音声を聞くときに前後に付ける余白（秒）
LISTEN_MARGIN_S = 0.1


def _recording_info(output_dir: Path) -> dict | None:
    path = output_dir / "recording.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def alignment_audio(output_dir: str | Path) -> Path | dict[str, Path]:
    """アラインメントに使う音声。1 人 1 マイクなら {話者: 音声}、そうでなければ全員を混ぜた音声。"""
    output_dir = Path(output_dir).expanduser().resolve()
    info = _recording_info(output_dir)
    if info is not None:
        if info.get("speakers"):
            return {speaker: Path(path) for speaker, path in info["speakers"].items()}
        return Path(info["mixed_wav"])
    # recording.json の無い古いフォルダ: 全員を混ぜた音声（*_mono.wav）を探す
    candidates = sorted(output_dir.glob("*_mono.wav"))
    if not candidates:
        raise FileNotFoundError(f"{output_dir} に音声（*_mono.wav）が見つかりません")
    return candidates[0]


def load_ipus(output_dir: str | Path) -> pd.DataFrame:
    path = Path(output_dir).expanduser().resolve() / "IPU.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} がありません")
    df = pd.read_csv(path, encoding="utf-8_sig")
    df["IPU"] = df["IPU"].fillna("").astype(str)
    df["speaker"] = df["speaker"].astype(str)
    return df[IPU_COLUMNS]


def ipu_audio(output_dir: str | Path, speaker: str, start: float, end: float) -> tuple[np.ndarray, int]:
    """IPU の区間の音声（前後に少し余白を付ける）。1 人 1 マイクなら、その人の音声から切り出す。"""
    audio_path = alignment_audio(output_dir)
    if isinstance(audio_path, dict):
        audio_path = audio_path.get(str(speaker)) or next(iter(audio_path.values()))
    info = sf.info(str(audio_path))
    first = max(int((start - LISTEN_MARGIN_S) * info.samplerate), 0)
    last = min(int((end + LISTEN_MARGIN_S) * info.samplerate), info.frames)
    audio, sample_rate = sf.read(str(audio_path), start=first, stop=max(last, first + 1), dtype="float32", always_2d=True)
    return audio.mean(axis=1), sample_rate


def validate_ipus(df: pd.DataFrame) -> list[str]:
    """直した IPU の表のおかしなところ（保存できない理由）を返す。"""
    problems = []
    for number, row in enumerate(df.itertuples(index=False), start=1):
        if not str(row.speaker).strip() or str(row.speaker) == "nan":
            problems.append(f"{number} 行目: 話者が空です")
        try:
            start, end = float(row.startTime), float(row.endTime)
        except (TypeError, ValueError):
            problems.append(f"{number} 行目: 時刻が数ではありません")
            continue
        if not np.isfinite(start) or not np.isfinite(end) or start < 0 or end <= start:
            problems.append(f"{number} 行目: 開始と終了の時刻がおかしいです（{row.startTime}〜{row.endTime}）")
    return problems


def save_ipus(output_dir: str | Path, df: pd.DataFrame) -> tuple[Path, Path | None]:
    """直した IPU の表を IPU.csv に保存する。元の IPU.csv は IPU.csv.<日時>.bak に控える。

    書き起こしは形態素解析・アラインメントで扱える形に正規化し、空になった行は除く。
    IPUID と tier は、開始時刻と話者から付け直す。戻り値は (保存した IPU.csv, 控え)。
    """
    from tranosuke.transcription import normalize_ipu_text

    output_dir = Path(output_dir).expanduser().resolve()
    problems = validate_ipus(df)
    if problems:
        raise ValueError("保存できません:\n" + "\n".join(problems))
    df = df.copy()
    df["speaker"] = df["speaker"].astype(str).str.strip()
    df["startTime"] = df["startTime"].astype(float).round(3)
    df["endTime"] = df["endTime"].astype(float).round(3)
    df["IPU"] = df["IPU"].fillna("").astype(str).map(normalize_ipu_text)
    df = df[df["IPU"] != ""]
    previous = load_ipus(output_dir) if (output_dir / "IPU.csv").exists() else None
    name = (
        str(previous["filename"].iloc[0])
        if previous is not None and not previous.empty
        else str(df["filename"].dropna().iloc[0]) if df["filename"].notna().any() else output_dir.name
    )
    audio = alignment_audio(output_dir)
    paths = audio.values() if isinstance(audio, dict) else [audio]
    digits = timecode_integer_digits(max(sf.info(str(path)).duration for path in paths))
    df["filename"] = name
    df["tier"] = "IPU_" + df["speaker"]
    df["IPUID"] = [f"{float_to_timecode(start, digits)}{speaker}" for start, speaker in zip(df["startTime"], df["speaker"])]
    df = df.sort_values(["startTime", "speaker"]).reset_index(drop=True)
    duplicated = df["IPUID"][df["IPUID"].duplicated()].tolist()
    if duplicated:
        raise ValueError("同じ話者で開始時刻が同じ IPU があります: " + ", ".join(duplicated))

    ipu_path = output_dir / "IPU.csv"
    backup = None
    if ipu_path.exists():
        backup = output_dir / f"IPU.csv.{datetime.now().strftime('%Y%m%d-%H%M%S')}.bak"
        shutil.copy2(ipu_path, backup)
    df[IPU_COLUMNS].to_csv(ipu_path, index=False, encoding="utf-8_sig")
    return ipu_path, backup


def redo_analysis(output_dir: str | Path, progress_callback: Callable[[float, str], None] | None = None) -> dict:
    """保存した IPU.csv から、形態素解析・アラインメント・書き出しをやり直す。"""
    from tranosuke.alignment import align_phonemes_and_words
    from tranosuke.export import export_annotations
    from tranosuke.morphology import analyze_ipus

    def report(value: float, message: str) -> None:
        if progress_callback is not None:
            progress_callback(value, message)

    output_dir = Path(output_dir).expanduser().resolve()
    df_ipu = load_ipus(output_dir)
    report(0.05, "形態素解析をやり直しています")
    df_morph = analyze_ipus(df_ipu)
    df_morph.to_csv(output_dir / "morpheme.csv", encoding="utf-8_sig", index=False)
    report(0.3, "アラインメントをやり直しています")
    result = align_phonemes_and_words(alignment_audio(output_dir), df_ipu, df_morph, output_dir=output_dir)
    report(0.95, "書き出しています")
    result["exported"] = export_annotations(output_dir)
    report(1.0, "やり直しが終わりました")
    return result
