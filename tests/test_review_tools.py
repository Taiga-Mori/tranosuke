import json

import numpy as np
import pandas as pd
import soundfile as sf

from tranosuke.anonymize import anonymize, review_words
from tranosuke.confidence import _BYTE_MAP, character_confidences
from tranosuke.editing import IPU_COLUMNS, highlight_confidence, load_ipus, save_ipus


def test_confidence_tracks_utf8_and_only_keeps_scores_for_unchanged_rows(tmp_path):
    encoder = {byte: char for char, byte in _BYTE_MAP.items()}

    class Tokenizer:
        def convert_ids_to_tokens(self, ids):
            raw = "東京[とうきょう]です。".encode()
            return ["".join(encoder[b] for b in part) for part in (raw[:2], raw[2:6], raw[6:])]

    scores = character_confidences(Tokenizer(), [0, 1, 2], [.3, .7, .9], "東京[とうきょう]です。", "東京です")
    assert scores == [.3, .7, .9, .9]
    assert highlight_confidence("東京です", json.dumps(scores), 0.5) == "<mark>東</mark>京です"
    frame = pd.DataFrame([["test", "A", "IPU_A", "001000A", 1.0, 2.0, "東京です"]], columns=IPU_COLUMNS)
    frame["confidence"] = 0.3
    frame["char_confidences"] = json.dumps(scores)
    frame.to_csv(tmp_path / "IPU.csv", index=False)
    sf.write(tmp_path / "test_mono.wav", np.zeros(48000), 16000)
    save_ipus(tmp_path, frame)
    assert load_ipus(tmp_path)["confidence"].iat[0] == 0.3
    frame.loc[0, "IPU"] = "大阪です"
    save_ipus(tmp_path, frame)
    assert pd.isna(load_ipus(tmp_path)["confidence"].iat[0])


def test_anonymization_masks_all_microphones_and_preserves_source(tmp_path, monkeypatch):
    from tranosuke import morphology

    frame = pd.DataFrame([["original", "A", "IPU_A", "001000A", 1.0, 2.0, "東京へ"]], columns=IPU_COLUMNS)
    frame.to_csv(tmp_path / "IPU.csv", index=False)
    monkeypatch.setattr(morphology, "analyze_ipus", lambda _: pd.DataFrame([
        {"IPUID": "001000A", "nth": 1, "orth": "東京", "pos": "名詞", "pos1": "固有名詞"},
        {"IPUID": "001000A", "nth": 2, "orth": "へ", "pos": "助詞", "pos1": "格助詞"},
    ]))
    wavs = [tmp_path / "a.wav", tmp_path / "b.wav"]
    for wav in wavs:
        sf.write(wav, np.full(48000, 0.4), 16000)
    (tmp_path / "recording.json").write_text(json.dumps({"speakers": dict(zip("AB", map(str, wavs)))}))
    assert [word.key for word in review_words(tmp_path)] == ["001000A:1"]
    output = anonymize(tmp_path, {"001000A:1"})
    assert pd.read_csv(output / "IPU.csv").at[0, "IPU"] == "■へ"
    assert pd.read_csv(tmp_path / "IPU.csv").at[0, "IPU"] == "東京へ"
    for index, wav in enumerate(wavs, start=1):
        source, _ = sf.read(wav)
        copy, _ = sf.read(output / f"recording_{index}.wav")
        np.testing.assert_array_equal(copy[:14400], source[:14400])
        np.testing.assert_array_equal(copy[33600:], source[33600:])
        assert np.max(np.abs(copy[16000:32000])) < 0.21


def _two_microphones(tmp_path):
    frame = pd.DataFrame([["original", "A", "IPU_A", "001000A", 1.0, 2.0, "東京へ"]], columns=IPU_COLUMNS)
    frame.to_csv(tmp_path / "IPU.csv", index=False)
    wavs = [tmp_path / "a.wav", tmp_path / "b.wav"]
    for wav in wavs:
        sf.write(wav, np.full(80000, 0.4), 16000)
    (tmp_path / "recording.json").write_text(json.dumps({"speakers": dict(zip("AB", map(str, wavs)))}))
    return wavs


def test_anonymization_bleeps_spans_only_on_chosen_microphones(tmp_path):
    from tranosuke.anonymize import audio_sources

    wavs = _two_microphones(tmp_path)
    assert [key for key, _, _ in audio_sources(tmp_path)] == ["A", "B"]
    # 3〜4 秒は B のマイクだけ、0.5〜1 秒は両方（語の候補は読まない。書き起こしはそのまま）
    output = anonymize(tmp_path, spans=[{"start": 3, "end": 4, "targets": ["B"]}, (0.5, 1.0, None)])
    assert pd.read_csv(output / "IPU.csv").at[0, "IPU"] == "東京へ"
    a, _ = sf.read(output / "recording_1.wav")
    b, _ = sf.read(output / "recording_2.wav")
    source, _ = sf.read(wavs[0])
    np.testing.assert_array_equal(a[16000:], source[16000:])  # A は 3〜4 秒を変えない
    assert np.max(np.abs(a[8000:16000])) < 0.21               # 両方に入れた区間
    assert np.max(np.abs(b[48000:64000])) < 0.21              # B だけの区間（余白は足さない）
    np.testing.assert_array_equal(b[40000:48000], source[40000:48000])
    np.testing.assert_array_equal(b[64000:], source[64000:])


def test_anonymization_refuses_bad_spans(tmp_path):
    import pytest

    from tranosuke.anonymize import parse_span

    _two_microphones(tmp_path)
    for spans in ([], [(2, 1, None)], [(1, 2, [])], [(1, 2, ["C"])], [(9, 10, None)]):
        with pytest.raises(ValueError):
            anonymize(tmp_path, spans=spans)
    assert not (tmp_path / "anonymized").exists()
    assert parse_span("12.3-13.1") == (12.3, 13.1, None)
    assert parse_span("1-2:A, B") == (1.0, 2.0, ["A", "B"])
    with pytest.raises(ValueError):
        parse_span("12.3")


def test_conversation_context_uses_mixed_audio_and_chronological_edits(tmp_path):
    from tranosuke.editing import context_audio, context_ipus, ipu_audio

    sr = 16000
    mixed, speaker = tmp_path / "mixed.wav", tmp_path / "speaker.wav"
    sf.write(mixed, np.full(20 * sr, 0.5), sr)
    sf.write(speaker, np.full(20 * sr, 0.25), sr)
    (tmp_path / "recording.json").write_text(json.dumps({
        "mixed_wav": str(mixed), "speakers": {"A": str(speaker)},
    }))
    focus, _ = ipu_audio(tmp_path, "A", 8, 9)
    conversation, _ = context_audio(tmp_path, 8, 9)
    assert np.all(focus == 0.25)
    assert len(conversation) == 11 * sr and np.all(conversation == 0.5)

    edited = pd.DataFrame([
        ("A", 8, 9, "確認中"), ("C", 11, 12, "続き"),
        ("B", 2, 4, "先行"), ("B", 7, 9, "重なり"), ("A", 15, 16, "範囲外"),
    ], columns=["speaker", "startTime", "endTime", "IPU"])
    context = context_ipus(edited, 0)
    assert context["IPU"].tolist() == ["先行", "重なり", "確認中", "続き"]
    assert context["選択"].tolist() == ["", "", "▶", ""]


def test_redo_updates_pending_changes_and_deletions(tmp_path, monkeypatch):
    from tranosuke import alignment, morphology
    from tranosuke.editing import redo_analysis

    sf.write(tmp_path / "demo_mono.wav", np.zeros(80000), 16000)
    rows = [
        ("demo", "A", "IPU_A", f"{i:03d}000A", float(i), i + .5, text)
        for i, text in enumerate(("あ", "い", "う"), start=1)
    ]
    frame = pd.DataFrame(rows, columns=IPU_COLUMNS)
    frame.to_csv(tmp_path / "IPU.csv", index=False)
    calls = []

    def morph(ipus):
        calls.append(ipus["IPU"].tolist())
        return ipus[["filename", "IPUID", "IPU"]].rename(columns={"IPU": "orth"})

    def align(audio, ipus, morphemes, output_dir):
        active = ipus[ipus["IPUID"].isin(morphemes["IPUID"])]
        for name, label in (("word", "orth"), ("phoneme", "phoneme"), ("mora", "kana")):
            id_name = f"{name}ID"
            items = active[["filename", "speaker", "startTime", "endTime"]].copy()
            items[id_name] = active["IPUID"]
            items[label] = active["IPU"]
            items.to_csv(output_dir / f"{name}.csv", index=False)
            active[["filename", "IPUID"]].assign(**{id_name: active["IPUID"]}).to_csv(
                output_dir / f"{name}2IPU.csv", index=False
            )

    monkeypatch.setattr(morphology, "analyze_ipus", morph)
    monkeypatch.setattr(alignment, "align_phonemes_and_words", align)
    redo_analysis(tmp_path)
    frame.loc[0, "IPU"] = "え"
    save_ipus(tmp_path, frame)
    frame.loc[0, "startTime"] = 1.1
    save_ipus(tmp_path, frame.drop(1))
    redo_analysis(tmp_path)

    assert calls == [["あ", "い", "う"], ["え"]]
    assert pd.read_csv(tmp_path / "word.csv")["orth"].tolist() == ["え", "う"]
    assert pd.read_csv(tmp_path / "mora2IPU.csv")["IPUID"].tolist() == ["001100A", "003000A"]

    save_ipus(tmp_path, frame.iloc[:0])
    redo_analysis(tmp_path)
    assert len(calls) == 2
    assert pd.read_csv(tmp_path / "word.csv").empty
    assert pd.read_csv(tmp_path / "stats_summary.csv")["n_ipus"].iat[0] == 0
