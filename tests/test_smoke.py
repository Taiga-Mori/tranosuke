"""
とらのすけのスモークテスト。

    pytest tests                         # 数秒で終わる基本テスト
    TRANOSUKE_RUN_SLOW=1 pytest tests    # sample.wav でコーパス一括作成まで実行
"""

import os
from pathlib import Path

import pandas as pd
import pytest
import soundfile as sf

from tranosuke.config import get_app_paths
from tranosuke.media import convert_media_to_wavs


REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_WAV = REPO_ROOT / "sample" / "sample.wav"
SAMPLE_3CH_WAV = REPO_ROOT / "sample" / "sample_3ch.wav"
SAMPLE_MP4 = REPO_ROOT / "sample" / "sample_video.mp4"


def test_base_dir_does_not_depend_on_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert get_app_paths().base_dir == REPO_ROOT


def test_convert_multichannel_wav(tmp_path):
    result = convert_media_to_wavs(SAMPLE_3CH_WAV, output_dir=tmp_path)

    mono_info = sf.info(str(result.mixed_mono_wav))
    assert mono_info.channels == 1
    assert mono_info.samplerate == 16000
    assert [path.name for path in result.channel_wavs] == [
        "sample_3ch_ch1.wav",
        "sample_3ch_ch2.wav",
        "sample_3ch_ch3.wav",
    ]
    for channel_wav in result.channel_wavs:
        assert sf.info(str(channel_wav)).channels == 1


def test_convert_video(tmp_path):
    result = convert_media_to_wavs(SAMPLE_MP4, output_dir=tmp_path, split_channels=False)
    assert sf.info(str(result.mixed_mono_wav)).duration > 0
    assert result.channel_wavs == []


def test_convert_rejects_file_without_audio(tmp_path):
    not_media = tmp_path / "not_media.mp4"
    not_media.write_text("this is not media")
    with pytest.raises(RuntimeError):
        convert_media_to_wavs(not_media, output_dir=tmp_path)


@pytest.mark.skipif(not get_app_paths().unidic_dir.exists(), reason="UniDic-CSJ が未ダウンロード")
def test_morphology():
    from tranosuke.morphology import analyze_ipus

    df_ipu = pd.DataFrame(
        [["sample", "SPEAKER_00", "IPU", "IPU_0001", 0.0, 1.0, "今日はいい天気です"]],
        columns=["filename", "speaker", "tier", "IPUID", "startTime", "endTime", "IPU"],
    )
    df_morph = analyze_ipus(df_ipu)

    assert len(df_morph) > 0
    assert "".join(df_morph["orth"]) == "今日はいい天気です"
    assert (df_morph["IPUID"] == "IPU_0001").all()
    assert df_morph["phonemes"].notna().all()


@pytest.mark.skipif(os.environ.get("TRANOSUKE_RUN_SLOW") != "1", reason="TRANOSUKE_RUN_SLOW=1 のときだけ実行")
def test_build_corpus(tmp_path):
    from tranosuke.config import initialize_app
    from tranosuke.corpus import build_corpus

    initialize_app()
    result = build_corpus(SAMPLE_WAV, output_dir=tmp_path, model_name="tiny")

    expected_columns = {
        result.ipu_csv: "filename,speaker,tier,IPUID,startTime,endTime,IPU,confidence,char_confidences",
        result.morpheme_csv: "filename,speaker,IPUID,orth,pos,pos1,pos2,pos3,cForm,cType,lemma,ruby,pron,phonemes,nth,len",
        result.word_csv: "filename,speaker,tier,wordID,startTime,endTime,orth,pos,pos1,pos2,pos3,cForm,cType,lemma,ruby,pron,phonemes,aligned",
        result.word2ipu_csv: "filename,wordID,IPUID,nth,len",
        result.phoneme_csv: "filename,speaker,tier,phonemeID,startTime,endTime,phoneme,aligned",
        result.phoneme2ipu_csv: "filename,phonemeID,IPUID,nth,len",
    }
    for csv_path, columns in expected_columns.items():
        df = pd.read_csv(csv_path)
        assert ",".join(df.columns) == columns, csv_path.name
        assert len(df) > 0, csv_path.name


def _write_custom_model(folder: Path, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "tranosuke.yaml").write_text(text, encoding="utf-8")
    return folder


def _use_model_folders(monkeypatch, tmp_path, config: dict | None = None):
    """自分のモデルを探す場所を tmp_path の下に向ける。"""
    from types import SimpleNamespace

    import tranosuke.transcription as transcription

    paths = SimpleNamespace(base_dir=tmp_path / "repo", models_dir=tmp_path / "home" / "models")
    monkeypatch.setattr(transcription, "get_app_paths", lambda: paths)
    monkeypatch.setattr(transcription, "read_user_config", lambda: config or {})
    return paths


def test_load_custom_asr_model_and_postprocess(tmp_path):
    from tranosuke.transcription import load_custom_asr_model

    folder = _write_custom_model(
        tmp_path / "my-model",
        """
label: 自分で学習したモデル
backend: qwen3-asr
max_new_tokens: 128
postprocess:
  - unwrap: '[(（]L\\s+([^()（）]+)[)）]'
  - remove: '[(（]\\s*L\\s*[)）]'
  - remove: '\\[[^\\]]*\\]'
  - replace: '\\(F ([^)]*)\\)'
    with: '\\1'
""",
    )
    model = load_custom_asr_model(folder)
    # name を省略するとフォルダ名になる
    assert model.name == "my-model"
    assert model.label == "自分で学習したモデル"
    assert model.backend == "qwen3-asr"
    assert model.max_new_tokens == 128
    assert model.beam_size == 5
    assert model.clean("(L うんそう)だね(L)漢字[かんじ](F えー)") == "うんそうだね漢字えー"
    # 当てはまらない文字はそのまま
    assert model.clean("Lサイズ(大)") == "Lサイズ(大)"


@pytest.mark.parametrize(
    "text, message",
    [
        ("backend: whisper.cpp\n", "backend は"),
        ("backend: qwen3-asr\npostprocess:\n  - unwrap: 'L'\n", "グループが必要"),
        ("backend: qwen3-asr\npostprocess:\n  - replace: 'L'\n", "with"),
        ("backend: qwen3-asr\npostprocess:\n  - remove: '('\n", "正規表現が正しくありません"),
        ("backend: qwen3-asr\npostprocess:\n  - remove: 'a'\n    unwrap: '(b)'\n", "どれか1つ"),
        ("backend: qwen3-asr\npostprocess:\n  - python: 'print(1)'\n", "どれか1つ"),
        ("backend: qwen3-asr\nscript: run.py\n", "知らない項目"),
        ("backend: qwen3-asr\nname: 'my model'\n", "name は"),
        ("backend: qwen3-asr\nbeam_size: 0\n", "beam_size"),
        # Python のオブジェクトを作る YAML のタグは読まない
        ("backend: !!python/object/apply:os.system ['echo x']\n", "YAML として読めません"),
    ],
)
def test_load_custom_asr_model_rejects_bad_settings(tmp_path, text, message):
    from tranosuke.transcription import load_custom_asr_model

    folder = _write_custom_model(tmp_path / "bad", text)
    with pytest.raises(ValueError, match=message):
        load_custom_asr_model(folder)


def test_find_custom_asr_models(tmp_path, monkeypatch):
    from tranosuke.transcription import find_custom_asr_models

    paths = _use_model_folders(monkeypatch, tmp_path, {"CUSTOM_ASR_MODELS": [str(tmp_path / "elsewhere" / "a")]})
    _write_custom_model(tmp_path / "elsewhere" / "a", "backend: qwen3-asr\n")
    _write_custom_model(paths.base_dir / "models" / "b", "backend: faster-whisper\nbeam_size: 10\n")
    _write_custom_model(paths.models_dir / "c", "backend: qwen3-asr\nname: b\n")  # 名前が b と重なる
    _write_custom_model(paths.models_dir / "d", "backend: qwen3-asr\nname: ruby-verbatim\n")  # 組み込みと重なる
    _write_custom_model(paths.models_dir / "e", "backend: nothing\n")  # 書き間違い
    (paths.models_dir / "plain").mkdir()  # tranosuke.yaml の無いフォルダは対象外

    errors: list[str] = []
    models = find_custom_asr_models(errors)
    assert sorted(models) == ["a", "b"]
    assert models["b"].backend == "faster-whisper"
    assert models["b"].beam_size == 10
    assert len(errors) == 3
    assert any("重なっている" in error and "/c" in error for error in errors)
    assert any("重なっている" in error and "/d" in error for error in errors)
    assert any("backend は" in error for error in errors)


def test_resolve_custom_asr_model(tmp_path, monkeypatch):
    from tranosuke.transcription import resolve_custom_asr_model

    paths = _use_model_folders(monkeypatch, tmp_path)
    _write_custom_model(paths.models_dir / "mine", "backend: qwen3-asr\n")
    _write_custom_model(paths.models_dir / "broken", "backend: qwen3-asr\nname: broken\npostprocess: remove\n")

    # 組み込みのモデルと Whisper のモデル名は None
    assert resolve_custom_asr_model("ruby-subtitle") is None
    assert resolve_custom_asr_model("large-v3") is None
    assert resolve_custom_asr_model("mine").path == paths.models_dir / "mine"
    # 見つからない名前は、読めなかったモデルの理由を添えて止める
    with pytest.raises(ValueError, match="broken") as error:
        resolve_custom_asr_model("broken")
    assert "postprocess は項目のリスト" in str(error.value)


def test_katakana_to_hepburn():
    from tranosuke.kana import hiragana_to_katakana, katakana_to_hepburn

    assert hiragana_to_katakana("がっこうゔ") == "ガッコウヴ"
    assert katakana_to_hepburn("ガッコウ") == "gakkou"
    assert katakana_to_hepburn("がっこう") == "gakkou"
    # 「ッチ」は tch、「ー」は直前の母音を繰り返す（前に母音が無ければ -）
    assert katakana_to_hepburn("マッチ") == "matchi"
    assert katakana_to_hepburn("キャー") == "kyaa"
    assert katakana_to_hepburn("ーア") == "-a"
    # 語末の「ッ」や、ナ行・マ行などの前の「ッ」は tsu（以前の pykakasi と同じ）
    assert katakana_to_hepburn("アッ") == "atsu"
    assert katakana_to_hepburn("アッナ") == "atsuna"
    assert katakana_to_hepburn("チェ") == "che"
    assert katakana_to_hepburn("ファイル") == "fairu"


def test_kana_to_phonemes():
    from tranosuke.morphology import kana_to_phonemes

    assert kana_to_phonemes("ガッコー") == "g a cl k o o"
    assert kana_to_phonemes("キンヨー") == "k i N y o o"
    assert kana_to_phonemes("サンフレッチェ") == "s a N f u r e cl ch e"
    assert kana_to_phonemes("アッ") == "a cl"


def _talk_bursts(n_speakers: int, seconds: float = 30.0, sample_rate: int = 16000, seed: int = 0):
    """話者が順番に話す音声を作る（声の代わりに帯域を絞ったノイズのかたまり）。返り値は (話者数, サンプル数)。"""
    import numpy as np
    from scipy.signal import butter, sosfilt

    rng = np.random.default_rng(seed)
    n = int(seconds * sample_rate)
    voices = np.zeros((n_speakers, n))
    sos = butter(4, [200, 3000], "bandpass", fs=sample_rate, output="sos")
    start = 0
    while start < n:
        speaker = rng.integers(n_speakers)
        length = int(rng.uniform(0.5, 2.0) * sample_rate)
        voices[speaker, start:start + length] = sosfilt(sos, rng.normal(size=len(voices[speaker, start:start + length])))
        start += length + int(rng.uniform(0.1, 0.6) * sample_rate)
    return voices


def test_analyze_channel_layout():
    import numpy as np
    from tranosuke.channels import analyze_channel_layout

    voices = _talk_bursts(3)
    mix = voices.sum(0)
    rng = np.random.default_rng(1)
    noise = lambda: 0.001 * rng.normal(size=voices.shape[1])

    assert analyze_channel_layout(mix[:, None]).kind == "mono"
    assert analyze_channel_layout(np.stack([mix, mix], 1)).kind == "duplicate"
    # 同じ場所の 2 本のマイク: 同じ音が少しずれて、少し小さく入る
    assert analyze_channel_layout(np.stack([mix[8:] + noise()[8:], 0.8 * mix[:-8] + noise()[:-8]], 1)).kind == "shared"
    # 1 人 1 マイク: 本人の声が大きく、ほかの人の声は 15 dB ほど小さく入る
    bleed = 10 ** (-15 / 20)
    mics = np.stack([voices[i] + bleed * (mix - voices[i]) + noise() for i in range(3)], 1)
    layout = analyze_channel_layout(mics)
    assert layout.kind == "per_speaker"
    assert layout.speaker_channels == [0, 1, 2]
    # 5 人のうち 2 人だけがマイクを付けた: ほかの 3 人の声は両方のマイクに同じくらい入る
    voices5 = _talk_bursts(5, seed=2)
    others = voices5[2:].sum(0) * 0.5
    mics2 = np.stack([voices5[i] + bleed * voices5[1 - i] + others + noise() for i in range(2)], 1)
    assert analyze_channel_layout(mics2).kind == "per_speaker"


def test_remove_bleed(tmp_path):
    import numpy as np
    from tranosuke.bleed import BLEED_SAMPLE_RATE, remove_bleed

    voices = _talk_bursts(2, seconds=8.0)
    mix = voices.sum(0)
    bleed = 10 ** (-12 / 20)
    paths = []
    for i in range(2):
        mic = voices[i] + bleed * np.roll(mix - voices[i], 16)
        path = tmp_path / f"mic{i + 1}.wav"
        sf.write(path, (0.3 * mic / np.abs(mic).max()).astype("float32"), 16000)
        paths.append(path)
    cleaned = remove_bleed(paths)
    assert [path.name for path in cleaned] == ["debleed_mic1.wav", "debleed_mic2.wav"]
    for path in cleaned:
        info = sf.info(path)
        assert info.samplerate == BLEED_SAMPLE_RATE and info.channels == 1
        assert abs(info.duration - 8.0) < 0.1
    assert (tmp_path / "debleed_mic1.json").exists()


def test_mora_alignment():
    from tranosuke.alignment import _group_moras, build_mora_alignment

    phonemes = "g a cl k o o ky o N t o".split()
    groups = _group_moras(phonemes)
    assert [" ".join(phonemes[i] for i in g) for g in groups] == ["g a", "cl", "k o", "o", "ky o", "N", "t o"]

    df_phon = pd.DataFrame(
        {
            "filename": "f",
            "speaker": "A",
            "IPUID": "001000A",
            "startTime": [1.0 + 0.1 * i for i in range(5)],
            "endTime": [1.1 + 0.1 * i for i in range(5)],
            "phoneme": ["k", "a", "N", "ky", "o"],
            "aligned": [True, True, True, True, False],
        }
    )
    df_mora = build_mora_alignment(df_phon, timecode_digits=3)
    assert df_mora["kana"].tolist() == ["カ", "ン", "キョ"]
    assert df_mora["mora"].tolist() == ["ka", "N", "kyo"]
    assert df_mora["startTime"].tolist() == pytest.approx([1.0, 1.2, 1.3])
    assert df_mora["endTime"].tolist() == pytest.approx([1.2, 1.3, 1.5])
    assert df_mora["aligned"].tolist() == [True, True, False]
    assert df_mora["moraID"].tolist() == ["001000A", "001200A", "001300A"]
    assert df_mora["tier"].unique().tolist() == ["Mora_A"]


def _write_annotation_csvs(folder: Path) -> None:
    pd.DataFrame(
        {
            "filename": "talk_mono", "speaker": ["A", "B", "A"], "tier": ["IPU_A", "IPU_B", "IPU_A"],
            "IPUID": ["000500A", "001000B", "002500A"], "startTime": [0.5, 1.0, 2.5], "endTime": [1.2, 2.0, 3.0],
            "IPU": ['かんき"です', "うん", "そう"],
        }
    ).to_csv(folder / "IPU.csv", index=False, encoding="utf-8_sig")
    pd.DataFrame(
        {
            "filename": "talk_mono", "speaker": "A", "tier": "Mora_A", "moraID": ["000500A", "000800A"],
            "startTime": [0.5, 0.8], "endTime": [0.8, 1.2], "mora": ["ka", "N"], "kana": ["カ", "ン"],
            "phonemes": ["k a", "N"], "aligned": True,
        }
    ).to_csv(folder / "mora.csv", index=False, encoding="utf-8_sig")


def test_export_annotations(tmp_path):
    import xml.etree.ElementTree as ElementTree
    from tranosuke.export import export_annotations

    _write_annotation_csvs(tmp_path)
    written = export_annotations(tmp_path)
    assert sorted(written) == ["ca", "eaf", "textgrid"]

    root = ElementTree.parse(written["eaf"]).getroot()
    tiers = {tier.get("TIER_ID"): tier for tier in root.findall("TIER")}
    # 話者ごとに層をそろえる（モーラの無い話者 B にも空の Mora_B を作る）
    assert list(tiers) == ["IPU_A", "Mora_A", "IPU_B", "Mora_B"]
    assert [a.text for a in tiers["IPU_A"].iter("ANNOTATION_VALUE")] == ['かんき"です', "そう"]
    slots = {s.get("TIME_SLOT_ID"): int(s.get("TIME_VALUE")) for s in root.iter("TIME_SLOT")}
    first = tiers["IPU_B"].find("ANNOTATION/ALIGNABLE_ANNOTATION")
    assert (slots[first.get("TIME_SLOT_REF1")], slots[first.get("TIME_SLOT_REF2")]) == (1000, 2000)

    textgrid = written["textgrid"].read_text(encoding="utf-8")
    assert "size = 4" in textgrid and 'name = "Mora_A"' in textgrid
    # 区間の間は空の区間で埋め、" は "" にする
    assert 'text = "かんき""です"' in textgrid
    assert "xmax = 3.0" in textgrid

    ca = written["ca"].read_text(encoding="utf-8").splitlines()
    body = [line for line in ca if line and not line.startswith("#")]
    assert body[0].endswith('A: かんき"です')
    assert body[1].endswith("B: [うん")
    assert body[2].strip() == "(0.5)"
    assert body[3].endswith("A: そう")


def test_overlapping_speech_is_kept_as_intervals():
    """別話者とは区間が重なってよく、すっぽり入るものだけ書き起こさない。"""
    from pyannote.core import Annotation, Segment

    from tranosuke.transcription import (
        _merge_speech_chunks,
        is_covered_by_another_speaker,
        merge_consecutive_turns,
    )

    # 話者 A の 2 つの区間の間に、重なった話者 B のあいづちが入っている
    annotation = Annotation()
    annotation[Segment(0.0, 10.0)] = "SPEAKER_00"
    annotation[Segment(4.0, 6.0)] = "SPEAKER_01"
    annotation[Segment(10.2, 12.0)] = "SPEAKER_00"
    merged = merge_consecutive_turns(annotation, max_gap_s=0.5)
    assert [(turn.start, turn.end, speaker) for turn, speaker in merged] == [
        (0.0, 12.0, "SPEAKER_00"),
        (4.0, 6.0, "SPEAKER_01"),
    ]

    chunks = _merge_speech_chunks(
        [
            {"speaker": "A", "start": 0.0, "end": 10.0},
            {"speaker": "B", "start": 4.0, "end": 6.0},
            {"speaker": "A", "start": 10.2, "end": 12.0},
        ],
        max_gap_s=0.5,
    )
    assert [(c["speaker"], c["start"], c["end"]) for c in chunks] == [("A", 0.0, 12.0), ("B", 4.0, 6.0)]

    # ど真ん中のあいづちは相手の発話に入っている。頭や末尾が少し重なるだけなら入っていない
    assert is_covered_by_another_speaker(chunks[1], chunks)
    assert not is_covered_by_another_speaker(chunks[0], chunks)
    tail = [{"speaker": "A", "start": 0.0, "end": 10.0}, {"speaker": "B", "start": 9.5, "end": 12.0}]
    assert not is_covered_by_another_speaker(tail[1], tail)


def _use_job_dir(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import tranosuke.job as job

    monkeypatch.setattr(job, "get_app_paths", lambda: SimpleNamespace(cache_dir=tmp_path / "cache"))
    monkeypatch.setattr(job, "_process", None)
    return job


def _write_running_job(job, tmp_path, **extra):
    record = {"id": "x", "task": "corpus", "name": "talk", "inputs": [str(tmp_path / "talk.wav")], "options": {},
              "status": "running", "started": job._now(), "finished": None, "progress": 0.0, "message": "",
              "error": None, "result_dir": None, "pid": None, "log": str(job.job_dir() / "job.log"), **extra}
    job._write_job(record)
    return record


def test_run_job_file_records_result_and_failure(tmp_path, monkeypatch):
    job = _use_job_dir(monkeypatch, tmp_path)

    def fake_task(record, progress):
        progress(0.5, "半分")
        if record["options"].get("broken"):
            raise RuntimeError("こわれた")
        record["result_dir"] = str(tmp_path)

    monkeypatch.setattr(job, "_run_task", fake_task)
    _write_running_job(job, tmp_path, pid=123)
    assert job.run_job_file(job._job_path()) == 0
    done = job._read_job()
    assert (done["status"], done["progress"], done["result_dir"], done["pid"]) == ("done", 1.0, str(tmp_path), 123)
    assert done["finished"]

    _write_running_job(job, tmp_path, options={"broken": True})
    assert job.run_job_file(job._job_path()) == 1
    failed = job._read_job()
    assert failed["status"] == "failed" and "こわれた" in failed["error"]


def test_dead_job_is_interrupted_and_forgotten(tmp_path, monkeypatch):
    job = _use_job_dir(monkeypatch, tmp_path)
    assert job.current_job() is None
    # 処理のプロセスがいなくなって「処理中」のまま残ったものは「中断」になる
    _write_running_job(job, tmp_path, pid=999999999)
    assert job.current_job()["status"] == "interrupted"
    assert not job.is_running()
    job.forget_finished_job()
    assert job.current_job() is None


def test_one_job_at_a_time_and_cancel(tmp_path, monkeypatch):
    import sys

    job = _use_job_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(job, "CANCEL_GRACE_S", 2.0)
    monkeypatch.setattr(job, "_command", lambda path: [sys.executable, "-c", "import time; time.sleep(60)"])
    audio = tmp_path / "talk.wav"
    sf.write(audio, [0.0] * 1600, 16000)

    with pytest.raises(FileNotFoundError):
        job.start_job("corpus", [str(tmp_path / "missing.wav")])
    with pytest.raises(ValueError):
        job.start_job("nothing", [str(audio)])
    started = job.start_job("corpus", [str(audio)], name="talk")
    assert started["status"] == "running" and started["pid"] and job.is_running()
    # 処理中は次を始められない
    with pytest.raises(ValueError):
        job.start_job("denoise", [str(audio)])
    pid = started["pid"]
    cancelled = job.cancel_job()
    assert cancelled["status"] == "cancelled"
    assert not job._process_alive(pid)
    assert job.cancel_job() is None  # もう止まっている
    # 止めたあとは次を始められる
    again = job.start_job("denoise", [str(audio)])
    assert again["task"] == "denoise"
    job.cancel_job()


def test_job_is_not_interrupted_while_its_process_starts(tmp_path, monkeypatch):
    """子を起こしている途中（pid を書き足す前）に画面が状態を聞いても、「中断」にしない。"""
    import subprocess
    import sys
    import threading

    job = _use_job_dir(monkeypatch, tmp_path)
    monkeypatch.setattr(job, "_command", lambda path: [sys.executable, "-c", "import time; time.sleep(60)"])
    audio = tmp_path / "talk.wav"
    sf.write(audio, [0.0] * 1600, 16000)
    seen = []
    real_popen = subprocess.Popen

    def slow_popen(*args, **kwargs):
        # 固めたアプリのように子の起動が遅いあいだに、別のスレッド（画面への返事）が状態を読む
        asking = threading.Thread(target=lambda: seen.append(job.current_job()))
        asking.start()
        asking.join(0.5)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(job.subprocess, "Popen", slow_popen)
    started = job.start_job("corpus", [str(audio)])
    for _ in range(50):
        if seen:
            break
        threading.Event().wait(0.1)
    assert seen and seen[0]["status"] == "running"
    assert job.current_job()["status"] == "running" and started["pid"]
    job.cancel_job()


@pytest.mark.skipif(not get_app_paths().unidic_dir.exists(), reason="UniDic-CSJ が未ダウンロード")
def test_job_runs_in_a_child_process(tmp_path, monkeypatch):
    """本物の子のプロセス（python -m tranosuke.job）で動かし、失敗が記録に残ることを確かめる。"""
    import time

    job = _use_job_dir(monkeypatch, tmp_path)
    audio = tmp_path / "talk.wav"
    sf.write(audio, [0.0] * 1600, 16000)
    # 回り込みの除去は 2 本以上のマイクが要るので、1 本だと子のプロセスの中で失敗する
    job._write_job({"id": "x", "task": "bleed", "name": "talk", "inputs": [str(audio)],
                    "options": {"output_dir": str(tmp_path / "out")}, "status": "running", "started": job._now(),
                    "finished": None, "progress": 0.0, "message": "", "error": None, "result_dir": None,
                    "pid": None, "log": str(tmp_path / "job.log")})
    import subprocess
    import sys

    code = subprocess.run([sys.executable, "-m", "tranosuke.job", str(job._job_path())],
                          capture_output=True, text=True, timeout=300).returncode
    record = job._read_job()
    assert code == 1
    assert record["status"] == "failed" and record["finished"]
    assert record["error"]


def test_context_is_passed_to_asr(tmp_path):
    import numpy as np
    from types import SimpleNamespace

    from tranosuke.cli import _pipeline_options, build_parser
    from tranosuke.transcription import DEFAULT_FILLER_PROMPT, _transcribe_qwen_asr_batch, whisper_initial_prompt

    class FakeQwen:
        def transcribe(self, audio, context, language):
            self.context, self.language = context, language
            return [SimpleNamespace(text="フッ素[ふっそ]") for _ in audio]

    model = FakeQwen()
    texts = _transcribe_qwen_asr_batch(model, [np.zeros(1600)], 16000, "ja", context="  歯磨きの話。フッ素  ")
    assert model.context == "歯磨きの話。フッ素" and model.language == "Japanese"
    assert texts == ["フッ素"]

    assert whisper_initial_prompt("") == DEFAULT_FILLER_PROMPT
    assert whisper_initial_prompt("歯磨きの話") == "歯磨きの話\n" + DEFAULT_FILLER_PROMPT

    context_file = tmp_path / "context.txt"
    context_file.write_text("山田先生、歯間ブラシ", encoding="utf-8")
    args = build_parser().parse_args(["corpus", "talk.wav", "--context-file", str(context_file)])
    assert _pipeline_options(args, corpus=True)["context"] == "山田先生、歯間ブラシ"
    args = build_parser().parse_args(["transcribe", "talk.wav", "--context", "フッ素"])
    assert _pipeline_options(args, corpus=False)["context"] == "フッ素"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["transcribe", "talk.wav", "--context", "a", "--context-file", str(context_file)])


def test_edit_and_save_ipus(tmp_path):
    import json
    import numpy as np
    from tranosuke.editing import ipu_audio, load_ipus, save_ipus, validate_ipus

    sf.write(tmp_path / "talk_mono.wav", np.linspace(-0.5, 0.5, 16000 * 12).astype("float32"), 16000)
    (tmp_path / "recording.json").write_text(
        json.dumps({"mixed_wav": str(tmp_path / "talk_mono.wav"), "speakers": {}}), encoding="utf-8"
    )
    pd.DataFrame(
        {"filename": "talk_mono", "speaker": ["A", "B"], "tier": ["IPU_A", "IPU_B"], "IPUID": ["001000A", "002000B"],
         "startTime": [1.0, 2.0], "endTime": [1.5, 3.0], "IPU": ["こんにちは", "ええと"]}
    ).to_csv(tmp_path / "IPU.csv", index=False, encoding="utf-8_sig")

    df = load_ipus(tmp_path)
    # 直す: 話者 B の時刻と書き起こし、行を足す、中身が空になる行（埋もれた区間の印として残る）
    df.loc[1, ["startTime", "IPU"]] = [2.25, "3時に"]
    df = pd.concat([df, pd.DataFrame([{"filename": "", "speaker": "C", "startTime": 10.0, "endTime": 11.0, "IPU": "うん"},
                                      {"filename": "", "speaker": "A", "startTime": 5.0, "endTime": 6.0, "IPU": "、"}])])
    ipu_path, backup = save_ipus(tmp_path, df)
    assert backup is not None and backup.exists() and "IPU.csv." in backup.name
    saved = pd.read_csv(ipu_path, encoding="utf-8_sig")
    assert saved["IPU"].fillna("").tolist() == ["こんにちは", "三時に", "", "うん"]  # 正規化し、空の行は残す
    assert saved["IPUID"].tolist() == ["001000A", "002250B", "005000A", "010000C"]
    assert saved["tier"].tolist() == ["IPU_A", "IPU_B", "IPU_A", "IPU_C"]
    assert set(saved["filename"]) == {"talk_mono"}

    bad = load_ipus(tmp_path)
    bad.loc[0, "endTime"] = 0.5
    assert validate_ipus(bad) and "1 行目" in validate_ipus(bad)[0]
    with pytest.raises(ValueError):
        save_ipus(tmp_path, bad)

    audio, sample_rate = ipu_audio(tmp_path, "A", 1.0, 1.5)
    assert sample_rate == 16000 and len(audio) == int(0.7 * 16000)


def test_mora_kana_uses_long_vowel_mark():
    from tranosuke.alignment import build_mora_alignment

    phonemes = "s o o n a N d a a i".split()
    df_phon = pd.DataFrame(
        {"filename": "f", "speaker": "A", "IPUID": "001000A", "startTime": [0.1 * i for i in range(len(phonemes))],
         "endTime": [0.1 * (i + 1) for i in range(len(phonemes))], "phoneme": phonemes, "aligned": True}
    )
    # 同じ母音が続けば「ー」、違う母音（ア→イ）はそのまま
    assert "".join(build_mora_alignment(df_phon, timecode_digits=3)["kana"]) == "ソーナンダーイ"


def test_check_custom_model(tmp_path, monkeypatch):
    import numpy as np
    import tranosuke.check_model as check_model

    folder = _write_custom_model(tmp_path / "mine", "backend: qwen3-asr\npostprocess:\n  - remove: '\\(L\\)'\n")
    audio = tmp_path / "talk.wav"
    sf.write(audio, np.zeros(int(16000 * 25), dtype="float32"), 16000)
    outputs = iter(["うん(L)そう", "(F えー)", "はい"])
    monkeypatch.setattr(check_model, "_transcribe_raw", lambda model, chunks, *args: [next(outputs) for _ in chunks])

    model, results = check_model.check_custom_model(folder, [audio], chunk_seconds=10, max_seconds=60)
    assert model.name == "mine"
    assert [(r.start, r.end) for r in results] == [(0.0, 10.0), (10.0, 20.0), (20.0, 25.0)]
    assert [r.cleaned for r in results] == ["うんそう", "(F えー)", "はい"]
    assert [r.has_leftover for r in results] == [False, True, False]


def test_normalize_cli(tmp_path):
    from tranosuke.cli import main

    source, output = tmp_path / "input.csv", tmp_path / "normalized.csv"
    pd.DataFrame({"startTime": [0.0], "endTime": [1.0], "IPU": ["５０円。"]}).to_csv(source, index=False)
    assert main(["normalize", str(source), "--output-csv", str(output)]) == 0
    assert pd.read_csv(output)["IPU"].tolist() == ["五十円"]


def test_luu_cli_reads_alignment_word_mapping(tmp_path):
    from tranosuke.cli import main

    word = tmp_path / "word.csv"
    keys = {"filename": ["demo"], "wordID": ["000100A"]}
    pd.DataFrame({
        **keys, "speaker": ["A"], "startTime": [0.1], "endTime": [0.7], "orth": ["はい"],
        "pos": ["感動詞"], "pos1": ["一般"],
    }).to_csv(word, index=False)
    pd.DataFrame({**keys, "IPUID": ["000100A"], "nth": [1], "len": [1]}).to_csv(
        tmp_path / "word2IPU.csv", index=False
    )
    assert main(["luu", str(word)]) == 0
    assert pd.read_csv(tmp_path / "word2luu.csv")["IPUID"].tolist() == ["000100A"]


def test_diarizen_base_model_specifications():
    """DiariZen のモデルの土台が、素の pyannote.audio の上で正しい仕様を作るか。"""
    from tranosuke.third_party.diarizen.base import DiariZenBaseModel

    model = DiariZenBaseModel(max_speakers_per_chunk=4, max_speakers_per_frame=4, duration=16)
    spec = model.specifications
    assert spec.duration == 16
    assert len(spec.classes) == 4
    assert spec.powerset and spec.powerset_max_classes == 4
    # 4 人までの同時発話を表す組み合わせの数
    assert model.powerset.num_powerset_classes == 16


def test_diarization_uses_no_huggingface_token():
    """話者分離のモデルが、トークンの要らないものになっているか。"""
    from tranosuke import diarization

    assert diarization.DIARIZATION_REPO == "BUT-FIT/diarizen-wavlm-large-s80-md-v2"
    assert "pyannote/speaker-diarization-community-1" not in open("tranosuke/transcription.py", encoding="utf-8").read()


def test_diarization_retries_with_smaller_batches_when_gpu_memory_runs_out():
    """GPU のメモリが足りないときは、まとめる数を半分にしてやり直し、次の話者でもその数を使う。"""
    from tranosuke import diarization

    class Pipeline:
        segmentation_batch_size = embedding_batch_size = 32
        device = "cpu"
        calls = []

        def __call__(self, file, hook=None, **bounds):
            self.calls.append(self.segmentation_batch_size)
            if self.segmentation_batch_size > 8:
                raise MemoryError("batch_size (32) is probably too large.")
            return "result"

    pipeline = Pipeline()
    assert diarization.diarize(pipeline, None, 16000) == "result"
    assert pipeline.calls == [32, 16, 8]
    assert pipeline.embedding_batch_size == 8
    assert diarization.diarize(pipeline, None, 16000) == "result"
    assert pipeline.calls[-1] == 8

    class Hopeless(Pipeline):
        segmentation_batch_size = embedding_batch_size = 2

        def __call__(self, file, hook=None, **bounds):
            raise MemoryError("too large")

    with pytest.raises(MemoryError):
        diarization.diarize(Hopeless(), None, 16000)
