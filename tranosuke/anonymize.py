"""作業用フォルダの書き起こしと WAV から、選んだ語を伏せたコピーを作る。"""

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


def _bleep(source: Path, destination: Path, times: list[tuple[float, float]]) -> None:
    with sf.SoundFile(source) as wav:
        spans = sorted((max(0, int((start - AUDIO_MARGIN) * wav.samplerate)),
                        min(len(wav), int(np.ceil((end + AUDIO_MARGIN) * wav.samplerate)))) for start, end in times)
        if any(first >= last for first, last in spans):
            raise ValueError("伏せ字の音声区間が WAV の範囲外です")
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


def anonymize(output_dir: str | Path, selected: set[str]) -> Path:
    root = Path(output_dir).expanduser().resolve()
    destination = root / "anonymized"
    if destination.exists():
        raise FileExistsError(f"{destination} はすでにあります")
    words = {word.key: word for word in review_words(root, all_words=True)}
    if not selected or not selected <= words.keys():
        raise ValueError("一覧から有効な伏せ字対象の ID を指定してください")

    ipus = load_ipus(root)[IPU_COLUMNS].set_index("IPUID", drop=False)
    chosen = [words[key] for key in selected]
    for word in sorted(chosen, key=lambda w: w.first_char, reverse=True):
        text = ipus.at[word.ipu_id, "IPU"]
        ipus.at[word.ipu_id, "IPU"] = text[:word.first_char] + MASK + text[word.last_char:]
    ipus["filename"] = "recording"
    audio = alignment_audio(root)
    sources = list(audio.values()) if isinstance(audio, dict) else [audio]
    times = [(word.start, word.end) for word in chosen]

    with TemporaryDirectory(dir=root, prefix=".anonymizing-") as staging:
        pending = Path(staging) / "anonymized"
        pending.mkdir()
        ipus.to_csv(pending / "IPU.csv", encoding="utf-8_sig", index=False)
        for i, source in enumerate(sources, start=1):
            name = f"recording_{i}.wav" if isinstance(audio, dict) else "recording.wav"
            _bleep(source, pending / name, times)
        pending.rename(destination)
    return destination
