"""CEJC の IC マイクで、同じ区間の回り込み除去あり・なしを話者別の CER で比較する。"""

import argparse
import json
from pathlib import Path

import soundfile as sf

from tranosuke.transcription import normalize_ipu_text, transcribe_media_to_ipu_csv


def normalized(text):
    return normalize_ipu_text(text).replace("ー", "")


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, left in enumerate(reference, 1):
        current = [i]
        for j, right in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("sessions", nargs="+")
    parser.add_argument("--seconds", type=int, default=180)
    args = parser.parse_args()
    refs = list(map(json.loads, args.manifest.open()))
    aggregate = {"raw": 0, "clean": 0, "reference_chars": 0}
    for session in args.sessions:
        selected = [row for row in refs if row["conv"] == session and row["end"] <= args.seconds
                    and "_IC" in row["wav"]]
        tracks = sorted({Path(row["wav"]) for row in selected})
        if len(tracks) < 2:
            raise ValueError(f"{session}: 話者別 IC マイクが2本以上必要です")
        output = args.output / session
        input_dir = output / "input"
        inputs, reference = [], {}
        for index, track in enumerate(tracks):
            with sf.SoundFile(track) as audio:
                data = audio.read(frames=audio.samplerate * args.seconds, dtype="float32")
                sr = audio.samplerate
            input_dir.mkdir(parents=True, exist_ok=True)
            path = input_dir / track.name
            sf.write(path, data, sr)
            inputs.append(path)
            items = sorted((row for row in selected if str(track) == row["wav"]), key=lambda row: row["start"])
            reference[chr(ord("A") + index)] = "".join(
                normalized("".join(text for text, tag in row["tokens"] if tag != "NV")) for row in items
            )
        report = {"session": session, "tracks": len(tracks), "reference_chars": sum(map(len, reference.values()))}
        aggregate["reference_chars"] += report["reference_chars"]
        for name in ("raw", "clean"):
            _, frame = transcribe_media_to_ipu_csv(
                inputs, output_dir=output / name, device="cuda", recording_mode="files", remove_bleed=name == "clean",
            )
            hypotheses = {speaker: "".join(map(normalized, group.sort_values("startTime")["IPU"]))
                          for speaker, group in frame.groupby("speaker")}
            edits = sum(edit_distance(text, hypotheses.get(speaker, "")) for speaker, text in reference.items())
            report[name] = {"edits": edits, "cer": edits / report["reference_chars"]}
            aggregate[name] += edits
            print(json.dumps({"session": session, "condition": name, **report[name]}), flush=True)
        (output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(aggregate), flush=True)


if __name__ == "__main__":
    main()
