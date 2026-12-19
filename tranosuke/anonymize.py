"""作業用フォルダの書き起こしと WAV から、伏せ字にしたコピーを作る。

伏せ方は 2 つ。選んだ語（書き起こしを ■ に、その時刻の音声を全部のマイクでピー音に）と、
時間で指定した区間（選んだマイクの音声だけをピー音に。書き起こしは変えない）。
ほかの人のマイクに回り込んでいることがあるので、区間ごとにピー音を入れる音声を選べる。"""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import soundfile as sf

from tranosuke.editing import IPU_COLUMNS, alignment_audio, load_ipus

MASK = "■"
AUDIO_MARGIN = 0.1


@dataclass(frozen=True)
class Span:
    """時間で指定して伏せる区間。targets はピー音を入れる音声のキー（audio_sources の key）。"""
    start: float
    end: float
    targets: tuple[str, ...]


@dataclass(frozen=True)
class Word:
    key: str
    ipu_id: str
    text: str
    first_char: int
    last_char: int
    start: float
    end: float
    proper_noun: bool


def _table(path):
    return pd.read_csv(path, encoding="utf-8_sig", keep_default_na=False)


def review_words(output_dir: str | Path, *, all_words: bool = False) -> list[Word]:
    from tranosuke.morphology import analyze_ipus

    root = Path(output_dir).expanduser().resolve()
    ipus = load_ipus(root).set_index("IPUID")
    morphs = analyze_ipus(ipus.reset_index())
    timings = {}
    if (root / "word.csv").is_file() and (root / "word2IPU.csv").is_file():
        aligned = _table(root / "word.csv").merge(_table(root / "word2IPU.csv"), on=["filename", "wordID"])
        timings = {(r.IPUID, r.nth): r for r in aligned.itertuples(index=False)}

    words = []
    for ipu_id, morph in morphs.groupby("IPUID", sort=False):
        ipu = ipus.loc[ipu_id]
        offset = 0
        for row in morph.itertuples(index=False):
            first = ipu.IPU.find(row.orth, offset)
            if first < 0:
                raise ValueError(f"{ipu_id} の形態素と書き起こしを対応付けられません")
            offset = first + len(row.orth)
            proper = row.pos == "名詞" and row.pos1 == "固有名詞"
            if not (all_words or proper):
                continue
            start, end = float(ipu.startTime), float(ipu.endTime)
            timing = timings.get((ipu_id, row.nth))
            if (timing is not None and str(timing.aligned).lower() in {"true", "1", "1.0"}
                    and timing.orth == row.orth and timing.speaker == ipu.speaker
                    and start <= timing.startTime < timing.endTime <= end):
                start, end = timing.startTime, timing.endTime
            words.append(Word(f"{ipu_id}:{row.nth}", ipu_id, row.orth, first, offset, start, end, proper))
    return words


def audio_sources(output_dir: str | Path) -> list[tuple[str, str, Path]]:
    """伏せ字にする音声の一覧 (キー, 画面に出す名前, パス)。1 人 1 マイクなら話者ごと、そうでなければ全員の 1 本。"""
    audio = alignment_audio(output_dir)
    if isinstance(audio, dict):
        return [(speaker, f"話者 {speaker} のマイク", Path(path)) for speaker, path in sorted(audio.items())]
    return [("all", "全員の音声", Path(audio))]


def parse_span(text: str) -> tuple[float, float, list[str] | None]:
    """「開始-終了」か「開始-終了:話者,話者」（CLI の --span）を読む。話者を省くと None（全部の音声）。"""
    times, _, targets = str(text).partition(":")
    try:
        start, end = (float(value) for value in times.split("-"))
    except ValueError as error:
        raise ValueError(f"区間は「開始-終了」か「開始-終了:A,B」の形で書いてください（{text}）") from error
    names = [name.strip() for name in targets.split(",") if name.strip()]
    return start, end, names or None


def _spans(raw, keys: list[str]) -> list[Span]:
    spans = []
    for number, item in enumerate(raw or [], start=1):
        if isinstance(item, dict):
            start, end, targets = item.get("start"), item.get("end"), item.get("targets")
        else:
            start, end, targets = item
        try:
            start, end = float(start), float(end)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{number} 番目の区間の時刻が数ではありません") from error
        if not 0 <= start < end:
            raise ValueError(f"{number} 番目の区間は、0 秒以上で、終わりを始まりより後にしてください（{start}〜{end} 秒）")
        targets = keys if targets is None else [str(key) for key in targets]
        if not targets:
            raise ValueError(f"{number} 番目の区間で、ピー音を入れる音声を 1 つ以上選んでください")
        unknown = sorted(set(targets) - set(keys))
        if unknown and keys == ["all"]:
            raise ValueError(f"{number} 番目の区間: この録音は全員で 1 本の音声なので、マイク（話者）は選べません")
        if unknown:
            raise ValueError(f"{number} 番目の区間のマイク {', '.join(unknown)} はありません（{' / '.join(keys)} から選んでください）")
        spans.append(Span(start, end, tuple(targets)))
    return spans


def _bleep(source: Path, destination: Path, times: list[tuple[float, float, float]]) -> None:
    """times は (開始, 終了, 前後に足す余白) の並び。"""
    with sf.SoundFile(source) as wav:
        spans = sorted((max(0, int((start - margin) * wav.samplerate)),
                        min(len(wav), int(np.ceil((end + margin) * wav.samplerate)))) for start, end, margin in times)
        if any(first >= last for first, last in spans):
            raise ValueError(f"伏せ字の区間が音声の長さ（{len(wav) / wav.samplerate:.2f} 秒）を超えています: {source.name}")
        merged = []
        for first, last in spans:
            if merged and first <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(last, merged[-1][1]))
            else:
                merged.append((first, last))
        with sf.SoundFile(destination, "w", samplerate=wav.samplerate, channels=wav.channels, subtype="PCM_16") as out:
            position = 0
            current = 0
            for frames in wav.blocks(blocksize=65536, dtype="float32", always_2d=True):
                stop = position + len(frames)
                while current < len(merged) and merged[current][1] <= position:
                    current += 1
                for first, last in merged[current:]:
                    if first >= stop:
                        break
                    begin, end = max(first, position), min(last, stop)
                    tone = .2 * np.sin(2 * np.pi * 1000 * np.arange(begin - first, end - first) / wav.samplerate)
                    frames[begin-position:end-position, :] = tone[:, None]
                out.write(frames)
                position = stop


def anonymize(output_dir: str | Path, selected: set[str] | None = None, spans=None) -> Path:
    """選んだ語（selected）と時間の区間（spans: {start, end, targets} か (start, end, targets) の並び。
    targets が None なら全部の音声）を伏せたコピーを、作業用フォルダの anonymized/ に作る。"""
    root = Path(output_dir).expanduser().resolve()
    destination = root / "anonymized"
    if destination.exists():
        raise FileExistsError(f"{destination} はすでにあります")
    selected = set(selected or ())
    sources = audio_sources(root)
    keys = [key for key, _, _ in sources]
    chosen_spans = _spans(spans, keys)
    if not selected and not chosen_spans:
        raise ValueError("伏せる語か区間を 1 つ以上指定してください")
    words = {word.key: word for word in review_words(root, all_words=True)} if selected else {}
    if not selected <= words.keys():
        raise ValueError("一覧から有効な伏せ字対象の ID を指定してください")

    ipus = load_ipus(root)[IPU_COLUMNS].set_index("IPUID", drop=False)
    chosen = [words[key] for key in selected]
    for word in sorted(chosen, key=lambda w: w.first_char, reverse=True):
        text = ipus.at[word.ipu_id, "IPU"]
        ipus.at[word.ipu_id, "IPU"] = text[:word.first_char] + MASK + text[word.last_char:]
    ipus["filename"] = "recording"
    # 語の時刻はアラインメントのずれに備えて前後に余白を足す。指定された区間はそのまま
    word_times = [(word.start, word.end, AUDIO_MARGIN) for word in chosen]

    with TemporaryDirectory(dir=root, prefix=".anonymizing-") as staging:
        pending = Path(staging) / "anonymized"
        pending.mkdir()
        ipus.to_csv(pending / "IPU.csv", encoding="utf-8_sig", index=False)
        for i, (key, _, source) in enumerate(sources, start=1):
            name = "recording.wav" if key == "all" else f"recording_{i}.wav"
            times = word_times + [(span.start, span.end, 0.0) for span in chosen_spans if key in span.targets]
            _bleep(source, pending / name, times)
        pending.rename(destination)
    return destination
