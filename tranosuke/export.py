"""書き起こしとアラインメントの結果を、ほかのツールで開ける形式に書き出す。

- ELAN（.eaf）: 話者ごとに IPU・単語・モーラ・音素の層（tier）を作り、音声ファイルとひも付ける。
- Praat（.TextGrid）: 同じ層を IntervalTier として書き出す（区間の間は空の区間で埋める）。
- 会話分析の書式（_ca.txt）: 発話を時刻順に番号付きで並べ、0.2 秒以上の間と、重なって始まった発話を示す簡易版。
- 基礎統計量（stats_speakers.csv・stats_summary.csv）: tranosuke.stats を参照。

作業用フォルダの IPU.csv・word.csv・mora.csv・phoneme.csv のうち、あるものを使う。
"""

import json
import xml.etree.ElementTree as ElementTree
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import soundfile as sf

EXPORT_FORMATS = {
    "eaf": "ELAN（.eaf）",
    "textgrid": "Praat（.TextGrid）",
    "ca": "会話分析の書式（_ca.txt）",
    "stats": "基礎統計量（stats_speakers.csv・stats_summary.csv）",
}
# (層の名前, CSV, ラベルの列)。話者ごとに、この順に並べる
LEVELS = [("IPU", "IPU.csv", "IPU"), ("Word", "word.csv", "orth"), ("Mora", "mora.csv", "kana"), ("Phoneme", "phoneme.csv", "phoneme")]
# 会話分析の書式で、独立した行に書く間の長さ（秒）
CA_MIN_GAP_S = 0.2


def _read_csv(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path, encoding="utf-8_sig")


def _load_tiers(output_dir: Path) -> list[tuple[str, str, pd.DataFrame]]:
    """(層の名前, 話者, その層の区間) を、話者ごとに IPU・単語・モーラ・音素の順で返す。"""
    tables = {}
    for level, file_name, label in LEVELS:
        df = _read_csv(output_dir / file_name)
        if df is None or (df.empty and level != "IPU"):
            continue
        df = df.rename(columns={label: "label"})
        df["label"] = df["label"].fillna("").astype(str)
        tables[level] = df
    if "IPU" not in tables:
        raise FileNotFoundError(f"{output_dir} に IPU.csv がありません")
    speakers = sorted(tables["IPU"]["speaker"].astype(str).unique())
    tiers = []
    for speaker in speakers:
        for level, _, _ in LEVELS:
            if level not in tables:
                continue
            df = tables[level]
            part = df[df["speaker"].astype(str) == speaker].sort_values(["startTime", "endTime"])
            tiers.append((f"{level}_{speaker}", speaker, part[["startTime", "endTime", "label"]].reset_index(drop=True)))
    return tiers


def _recording_audio(output_dir: Path) -> tuple[Path | None, list[Path]]:
    """recording.json から、全員を混ぜた音声と話者ごとの音声を返す（無ければ (None, [])）。"""
    path = output_dir / "recording.json"
    if not path.exists():
        return None, []
    info = json.loads(path.read_text(encoding="utf-8"))
    return Path(info["mixed_wav"]), [Path(p) for p in info.get("speakers", {}).values()]


def _clean_intervals(df: pd.DataFrame) -> list[tuple[float, float, str]]:
    """重なりを切り詰め、長さ 0 の区間を除いた (開始, 終了, ラベル) の並び。"""
    intervals = []
    for start, end, label in zip(df["startTime"].astype(float), df["endTime"].astype(float), df["label"]):
        if intervals and start < intervals[-1][1]:
            previous_start, _, previous_label = intervals[-1]
            intervals[-1] = (previous_start, start, previous_label)
            if intervals[-1][1] <= intervals[-1][0]:
                intervals.pop()
        if end > start:
            intervals.append((round(start, 4), round(end, 4), label))
    return intervals


def _praat_text(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def write_textgrid(tiers, duration: float, path: Path) -> Path:
    lines = ['File type = "ooTextFile"', 'Object class = "TextGrid"', "", "xmin = 0", f"xmax = {duration}", "tiers? <exists>",
             f"size = {len(tiers)}", "item []:"]
    for number, (name, _, df) in enumerate(tiers, start=1):
        filled, cursor = [], 0.0
        for start, end, label in _clean_intervals(df):
            start, end = max(start, cursor), min(end, duration)
            if end <= start:
                continue
            if start > cursor:
                filled.append((cursor, start, ""))
            filled.append((start, end, label))
            cursor = end
        if cursor < duration:
            filled.append((cursor, duration, ""))
        lines += [f"    item [{number}]:", '        class = "IntervalTier"', f"        name = {_praat_text(name)}",
                  "        xmin = 0", f"        xmax = {duration}", f"        intervals: size = {len(filled)}"]
        for index, (start, end, label) in enumerate(filled, start=1):
            lines += [f"        intervals [{index}]:", f"            xmin = {start}", f"            xmax = {end}",
                      f"            text = {_praat_text(label)}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_eaf(tiers, media: list[Path], path: Path) -> Path:
    root = ElementTree.Element(
        "ANNOTATION_DOCUMENT",
        {
            "AUTHOR": "",
            "DATE": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "FORMAT": "3.0",
            "VERSION": "3.0",
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xsi:noNamespaceSchemaLocation": "http://www.mpi.nl/tools/elan/EAFv3.0.xsd",
        },
    )
    header = ElementTree.SubElement(root, "HEADER", {"MEDIA_FILE": "", "TIME_UNITS": "milliseconds"})
    for media_path in media:
        media_path = media_path.resolve()
        ElementTree.SubElement(
            header,
            "MEDIA_DESCRIPTOR",
            {"MEDIA_URL": media_path.as_uri(), "MIME_TYPE": "audio/x-wav", "RELATIVE_MEDIA_URL": f"./{media_path.name}"},
        )
    time_order = ElementTree.SubElement(root, "TIME_ORDER")
    slots: dict[int, str] = {}

    def slot(seconds: float) -> str:
        milliseconds = int(round(seconds * 1000))
        if milliseconds not in slots:
            slots[milliseconds] = f"ts{len(slots) + 1}"
        return slots[milliseconds]

    tier_elements, annotation_count = [], 0
    for name, speaker, df in tiers:
        tier = ElementTree.Element("TIER", {"LINGUISTIC_TYPE_REF": "default-lt", "PARTICIPANT": speaker, "TIER_ID": name})
        for start, end, label in _clean_intervals(df):
            if int(round(end * 1000)) <= int(round(start * 1000)):
                continue
            annotation_count += 1
            annotation = ElementTree.SubElement(tier, "ANNOTATION")
            alignable = ElementTree.SubElement(
                annotation,
                "ALIGNABLE_ANNOTATION",
                {"ANNOTATION_ID": f"a{annotation_count}", "TIME_SLOT_REF1": slot(start), "TIME_SLOT_REF2": slot(end)},
            )
            ElementTree.SubElement(alignable, "ANNOTATION_VALUE").text = label
        tier_elements.append(tier)
    for milliseconds, slot_id in sorted(slots.items()):
        ElementTree.SubElement(time_order, "TIME_SLOT", {"TIME_SLOT_ID": slot_id, "TIME_VALUE": str(milliseconds)})
    ElementTree.SubElement(header, "PROPERTY", {"NAME": "lastUsedAnnotationId"}).text = str(annotation_count)
    root.extend(tier_elements)
    ElementTree.SubElement(
        root, "LINGUISTIC_TYPE", {"GRAPHIC_REFERENCES": "false", "LINGUISTIC_TYPE_ID": "default-lt", "TIME_ALIGNABLE": "true"}
    )
    tree = ElementTree.ElementTree(root)
    ElementTree.indent(tree)
    tree.write(path, encoding="UTF-8", xml_declaration=True)
    return path


def write_ca_transcript(df_ipu: pd.DataFrame, path: Path) -> Path:
    """会話分析の書式（簡易版）。IPU 単位なので、重なりの位置は発話の始まりだけを示す。"""
    rows = df_ipu.sort_values(["startTime", "speaker"]).reset_index(drop=True)
    width = max(len(str(len(rows))), 2)
    indent = " " * (width + 2) + "    "
    lines = [
        "# 会話分析の書式（簡易版）。とらのすけが IPU.csv から自動で作ったもの。",
        f"# [ はほかの人の発話と重なって始まった発話、( ) 内の数字は {CA_MIN_GAP_S} 秒以上の間（秒）。",
        "# (( )) 内はとらのすけの注記。",
        "",
    ]
    latest_end: dict[str, float] = {}
    for number, row in enumerate(rows.itertuples(index=False), start=1):
        start, end, speaker = float(row.startTime), float(row.endTime), str(row.speaker)
        overall_end = max(latest_end.values(), default=None)
        if overall_end is not None and start - overall_end >= CA_MIN_GAP_S:
            lines.append(f"{indent}({start - overall_end:.1f})")
        overlapped = any(other != speaker and other_end > start for other, other_end in latest_end.items())
        text = "" if pd.isna(row.IPU) else str(row.IPU)
        if not text.strip():
            # 相手の発話にすっぽり入っていて書き起こせなかった区間
            text = "(( 聞き取れず ))"
        lines.append(f"{str(number).rjust(width)}  {speaker}: {'[' if overlapped else ''}{text}")
        latest_end[speaker] = max(latest_end.get(speaker, 0.0), end)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def export_annotations(
    output_dir: str | Path,
    formats: list[str] | tuple[str, ...] = tuple(EXPORT_FORMATS),
    audio_path: str | Path | None = None,
    *,
    name: str | None = None,
) -> dict[str, Path]:
    """作業用フォルダの CSV を、指定した形式で同じフォルダに書き出す。戻り値は {形式: 書き出したファイル}。

    audio_path を省くと、recording.json の音声（無ければ IPU の最後の終了時刻まで）を使う。
    """
    output_dir = Path(output_dir).expanduser().resolve()
    unknown = set(formats) - set(EXPORT_FORMATS)
    if unknown:
        raise ValueError(f"書き出せる形式は {' / '.join(EXPORT_FORMATS)} です（{', '.join(sorted(unknown))}）")
    tiers = _load_tiers(output_dir)
    df_ipu = _read_csv(output_dir / "IPU.csv")
    mixed_wav, speaker_wavs = _recording_audio(output_dir)
    main_audio = Path(audio_path).expanduser().resolve() if audio_path else mixed_wav
    if main_audio is not None and main_audio.exists():
        duration = sf.info(str(main_audio)).duration
    else:
        duration = float(max((df["endTime"].max() for _, _, df in tiers if not df.empty), default=0.0))
        main_audio = None
    duration = round(max([duration] + [float(df["endTime"].max()) for _, _, df in tiers if not df.empty]), 4)
    name = str(df_ipu["filename"].iloc[0]) if not df_ipu.empty else name or output_dir.name
    media = ([main_audio] if main_audio else []) + [path for path in speaker_wavs if path.exists()]
    written = {}
    if "eaf" in formats:
        written["eaf"] = write_eaf(tiers, media, output_dir / f"{name}.eaf")
    if "textgrid" in formats:
        written["textgrid"] = write_textgrid(tiers, duration, output_dir / f"{name}.TextGrid")
    if "ca" in formats:
        written["ca"] = write_ca_transcript(df_ipu, output_dir / f"{name}_ca.txt")
    if "stats" in formats:
        from tranosuke.stats import write_stats

        written.update(write_stats(output_dir))
    return written
