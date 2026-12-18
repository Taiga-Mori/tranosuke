"""書き起こし（IPU.csv）を確かめて直し、形態素解析・アラインメント・書き出しをやり直す。"""

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import soundfile as sf

from tranosuke.confidence import COLUMNS as CONFIDENCE_COLUMNS
from tranosuke.utils import float_to_timecode, timecode_integer_digits

IPU_COLUMNS = ["filename", "speaker", "tier", "IPUID", "startTime", "endTime", "IPU"]
# 区間の音声を聞くときに前後に付ける余白（秒）
LISTEN_MARGIN_S = 0.1
CONTEXT_MARGIN_S = 5.0
_ANALYSIS_BASELINE = ".analysis_ipus.csv"
_ALIGNMENT_TABLES = ("word", "phoneme", "mora")
_ANALYSIS_FILES = ("morpheme.csv",) + tuple(
    filename for name in _ALIGNMENT_TABLES for filename in (f"{name}.csv", f"{name}2IPU.csv")
)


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
    return df.reindex(columns=IPU_COLUMNS + CONFIDENCE_COLUMNS)


def confidence_key(row) -> tuple:
    return tuple(row[column] for column in ("speaker", "startTime", "endTime", "IPU"))


def confidence_by_ipu(df: pd.DataFrame) -> dict:
    return {confidence_key(row): (row["confidence"], row["char_confidences"])
            for row in df.to_dict("records")}


def highlight_confidence(text: str, scores, threshold: float) -> str:
    from html import escape

    try:
        probabilities = json.loads(scores)
    except (TypeError, ValueError):
        return ""
    if not isinstance(probabilities, list) or len(probabilities) != len(text):
        return ""
    return "".join(
        f'<mark>{escape(char)}</mark>' if isinstance(score, (int, float)) and 0 <= score < threshold
        else escape(char)
        for char, score in zip(text, probabilities)
    )


def ipu_audio(output_dir: str | Path, speaker: str, start: float, end: float) -> tuple[np.ndarray, int]:
    """IPU の区間の音声（前後に少し余白を付ける）。1 人 1 マイクなら、その人の音声から切り出す。"""
    audio_path = alignment_audio(output_dir)
    if isinstance(audio_path, dict):
        audio_path = audio_path.get(str(speaker)) or next(iter(audio_path.values()))
    return _read_audio_interval(audio_path, start - LISTEN_MARGIN_S, end + LISTEN_MARGIN_S)


def context_audio(output_dir: str | Path, start: float, end: float) -> tuple[np.ndarray, int]:
    """全員の音声から、選択区間とその前後を切り出す。"""
    root = Path(output_dir).expanduser().resolve()
    info = _recording_info(root)
    mixed_wav = info.get("mixed_wav") if info else None
    audio_path = Path(mixed_wav) if mixed_wav else alignment_audio(root)
    if isinstance(audio_path, dict):
        raise FileNotFoundError("全話者を含む音声が見つかりません")
    return _read_audio_interval(audio_path, start - CONTEXT_MARGIN_S, end + CONTEXT_MARGIN_S)


def context_ipus(edited: pd.DataFrame, row_index: int) -> pd.DataFrame:
    """聞ける範囲と重なる区間を、編集途中の表から時刻順に返す。"""
    start = pd.to_numeric(edited["startTime"], errors="coerce")
    end = pd.to_numeric(edited["endTime"], errors="coerce")
    inside = ((start < end.iat[row_index] + CONTEXT_MARGIN_S) & (end > start.iat[row_index] - CONTEXT_MARGIN_S)).fillna(False)
    selected = np.arange(len(edited)) == row_index
    context = edited.loc[inside | selected, ["speaker", "startTime", "endTime", "IPU"]].copy()
    context.insert(0, "選択", np.where(selected[inside.to_numpy() | selected], "▶", ""))
    return context.sort_values(["startTime", "endTime", "speaker"], kind="stable")


def _read_audio_interval(path: Path, start: float, end: float) -> tuple[np.ndarray, int]:
    with sf.SoundFile(path) as wav:
        if not np.isfinite(start) or not np.isfinite(end) or end <= start:
            raise ValueError("再生する区間の時刻が正しくありません")
        first = max(0, int(start * wav.samplerate))
        last = min(len(wav), int(np.ceil(end * wav.samplerate)))
        if last <= first:
            raise ValueError("再生する区間が音声の範囲外です")
        wav.seek(first)
        audio = wav.read(last - first, dtype="float32", always_2d=True)
        return audio.mean(axis=1), wav.samplerate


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

    書き起こしは形態素解析・アラインメントで扱える形に正規化する。中身が空の行は、
    相手の声に埋もれて書き起こせなかった区間の印として残す（消すには行ごと削除する）。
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
    columns = IPU_COLUMNS.copy()
    if previous is not None and previous["confidence"].notna().any():
        original = confidence_by_ipu(previous)
        scores = [original.get(confidence_key(row), (None, None)) for row in df.to_dict("records")]
        df[CONFIDENCE_COLUMNS] = pd.DataFrame(scores, index=df.index, columns=CONFIDENCE_COLUMNS)
        columns += CONFIDENCE_COLUMNS
    baseline = output_dir / _ANALYSIS_BASELINE
    with TemporaryDirectory(dir=output_dir) as temp_dir:
        pending = Path(temp_dir) / ipu_path.name
        df[columns].to_csv(pending, index=False, encoding="utf-8_sig")
        if not baseline.exists():
            # 古いフォルダで IPU.csv が派生表より新しい場合は、解析済みの状態を特定できない。
            known = previous is not None and all((output_dir / f).is_file() for f in _ANALYSIS_FILES)
            if known and ipu_path.stat().st_mtime_ns <= (output_dir / "mora2IPU.csv").stat().st_mtime_ns:
                shutil.copyfile(ipu_path, Path(temp_dir) / baseline.name)
                (Path(temp_dir) / baseline.name).replace(baseline)
        pending.replace(ipu_path)
    return ipu_path, backup


def _merge_analysis_tables(source: Path, staged: Path, changed: set[str], has_updates: bool) -> None:
    """対応表を使い、変更・削除した IPU に属する旧データを差し替える。"""
    def read(path: Path) -> pd.DataFrame:
        return pd.read_csv(path, encoding="utf-8_sig", dtype=str, keep_default_na=False)

    def merge(name: str, old: pd.DataFrame, key: str) -> None:
        path = staged / name
        kept = old.loc[~old[key].isin(changed)]
        updated = pd.concat([kept, read(path)], ignore_index=True) if has_updates else kept
        updated.sort_values(key, kind="stable").to_csv(path, encoding="utf-8_sig", index=False)

    morph = read(source / "morpheme.csv")
    merge("morpheme.csv", morph, "IPUID")
    for name in _ALIGNMENT_TABLES:
        table_name, mapping_name, item_id = f"{name}.csv", f"{name}2IPU.csv", f"{name}ID"
        mapping = read(source / mapping_name)
        items = read(source / table_name)
        keys = ["filename", item_id]
        if mapping.duplicated(keys).any() or items.duplicated(keys).any():
            raise ValueError("解析結果の ID が重複しています")
        items = items.merge(mapping[keys + ["IPUID"]], on=keys, how="left", validate="one_to_one")
        if items["IPUID"].isna().any() or len(items) != len(mapping):
            raise ValueError("解析結果と IPU の対応表が一致しません")
        kept = items.loc[~items["IPUID"].isin(changed), :].drop(columns="IPUID")
        path = staged / table_name
        updated = pd.concat([kept, read(path)], ignore_index=True) if has_updates else kept
        if updated.duplicated(keys).any():
            raise ValueError("再解析後の ID が重複しています")
        merge(mapping_name, mapping, "IPUID")
        ordered = read(staged / mapping_name)[keys].merge(updated, on=keys, how="left", validate="one_to_one")
        ordered[updated.columns].to_csv(path, encoding="utf-8_sig", index=False)


def redo_analysis(output_dir: str | Path, progress_callback: Callable[[float, str], None] | None = None) -> dict:
    """変更された IPU の解析を更新し、会話全体の成果物を書き出す。"""
    from tranosuke.alignment import align_phonemes_and_words
    from tranosuke.export import export_annotations
    from tranosuke.morphology import analyze_ipus

    def report(value: float, message: str) -> None:
        if progress_callback is not None:
            progress_callback(value, message)

    output_dir = Path(output_dir).expanduser().resolve()
    ipu_path = output_dir / "IPU.csv"
    original_csv = ipu_path.read_bytes()
    df_ipu = load_ipus(output_dir)
    baseline = output_dir / _ANALYSIS_BASELINE
    try:
        previous = pd.read_csv(baseline, encoding="utf-8_sig")
    except (FileNotFoundError, pd.errors.EmptyDataError):
        previous = None
    incremental = previous is not None and all((output_dir / filename).is_file() for filename in _ANALYSIS_FILES)
    if incremental and baseline.stat().st_mtime_ns < (output_dir / "mora2IPU.csv").stat().st_mtime_ns:
        incremental = False
    changed = set()
    if incremental:
        old = {row["IPUID"]: confidence_key(row) for row in previous.to_dict("records")}
        current = {row["IPUID"]: confidence_key(row) for row in df_ipu.to_dict("records")}
        changed = {key for key in old.keys() | current.keys() if old.get(key) != current.get(key)}
    updates = df_ipu[df_ipu["IPUID"].isin(changed)] if incremental else df_ipu

    with TemporaryDirectory(dir=output_dir) as temp_dir:
        staged = Path(temp_dir)

        def analyze(rows: pd.DataFrame) -> None:
            report(0.05, f"{len(rows)} 件の形態素解析を実行しています")
            morph = analyze_ipus(rows)
            morph.to_csv(staged / "morpheme.csv", encoding="utf-8_sig", index=False)
            report(0.3, "アラインメントを実行しています")
            # 変更のない IPU も渡し、切り出しの余白を決める境界には引き続き使う。
            align_phonemes_and_words(alignment_audio(output_dir), df_ipu, morph, output_dir=staged)

        if not incremental or not updates.empty:
            analyze(updates)
        if incremental:
            try:
                _merge_analysis_tables(output_dir, staged, changed, not updates.empty)
            except (ValueError, KeyError):
                analyze(df_ipu)
        (staged / "IPU.csv").write_bytes(original_csv)
        recording = output_dir / "recording.json"
        if recording.is_file():
            shutil.copy2(recording, staged / recording.name)
        report(0.95, "会話全体を書き出しています")
        name = str(previous["filename"].iat[0]) if df_ipu.empty and previous is not None and not previous.empty else None
        exported = export_annotations(staged, name=name or output_dir.name)
        if ipu_path.read_bytes() != original_csv:
            raise RuntimeError("解析中に IPU.csv が更新されました。もう一度再解析してください")
        # 出力更新の途中で失敗した場合、次回は全件を作り直せるようにする。
        baseline.write_text("", encoding="utf-8")
        for path in [*(staged / f for f in _ANALYSIS_FILES), *exported.values()]:
            path.replace(output_dir / path.name)
        baseline.unlink()
    report(1.0, "やり直しが終わりました")
    return {"exported": {key: output_dir / path.name for key, path in exported.items()}}
