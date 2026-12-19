"""新しい画面（tranosuke.web）のサーバと、コーパス作成の書き出しの選択の試験。"""

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from tranosuke.corpus import HIDDEN_CSV_DIR, _hide_csv
from tranosuke.recording import _common_name
from tranosuke.web import server


@pytest.mark.parametrize(
    "names, expected",
    [
        (["chiba0132-A.wav", "chiba0132-B.wav"], "chiba0132"),
        (["C002_008_IC01.wav", "C002_008_IC03.wav"], "C002_008"),
        (["talk_spk1.wav", "talk_spk2.wav"], "talk"),
        (["x_1.wav", "x_2.wav"], "x"),
        (["a.wav", "b.wav"], "a"),
    ],
)
def test_common_name_drops_speaker_tags(names, expected):
    assert _common_name([Path(name) for name in names]) == expected


def test_hide_csv_moves_only_csv(tmp_path):
    for name in ("IPU.csv", "word.csv", "talk.eaf"):
        (tmp_path / name).write_text("x")
    hidden = _hide_csv(tmp_path)
    assert hidden == tmp_path / HIDDEN_CSV_DIR
    assert sorted(p.name for p in hidden.iterdir()) == ["IPU.csv", "word.csv"]
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["talk.eaf"]


def test_check_paths_expands_folders(tmp_path):
    (tmp_path / "a.wav").write_bytes(b"")
    (tmp_path / "b.mp4").write_bytes(b"")
    (tmp_path / "note.txt").write_text("x")
    found = server.check_paths([str(tmp_path), str(tmp_path / "note.txt"), "/no/such.wav"])
    assert [(item["name"], item["ok"]) for item in found] == [("a.wav", True), ("b.mp4", True), ("note.txt", False), ("such.wav", False)]


def test_job_options():
    options = server.job_options({"formats": ["eaf"], "num_speakers": 2, "remove_bleed": False})
    assert options["export_formats"] == ["eaf"]
    assert options["keep_csv"] is False
    assert options["num_speakers"] == 2
    assert options["remove_bleed"] is False
    assert server.job_options({"formats": ["csv"]})["export_formats"] == []
    with pytest.raises(ValueError):
        server.job_options({"formats": []})


def _capture_jobs(monkeypatch) -> list:
    import tranosuke.job as job

    started = []
    monkeypatch.setattr(job, "start_job", lambda task, inputs, options=None, name="": started.append(
        (task, [Path(p).name for p in inputs], options or {}, name)) or {"task": task})
    return started


def test_start_task_makes_one_corpus_job(tmp_path, monkeypatch):
    started = _capture_jobs(monkeypatch)
    for name in ("talk_A.wav", "talk_B.wav", "solo.wav"):
        (tmp_path / name).write_bytes(b"")
    settings = {"output_dir": str(tmp_path / "out"), "formats": ["csv", "eaf"]}
    server.start_task("corpus", {"media": [str(tmp_path / "talk_A.wav"), str(tmp_path / "talk_B.wav")]}, settings)
    server.start_task("corpus", {"media": [str(tmp_path / "solo.wav")]}, settings)
    assert [(task, name, Path(options["output_dir"]).name) for task, _, options, name in started] == [
        ("corpus", "talk", "talk"), ("corpus", "solo", "solo")]
    # 話者ごとのファイルが 2 本以上なら、録り方はいつも「話者ごとのファイル」
    assert [options["recording_mode"] for _, _, options, _ in started] == ["files", "auto"]
    with pytest.raises(ValueError):
        server.start_task("corpus", {"media": [str(tmp_path / "missing.wav")]}, {})
    with pytest.raises(ValueError):
        server.start_task("corpus", {"media": []}, {})
    with pytest.raises(ValueError):  # 回り込みの除去は 2 本以上
        server.start_task("bleed", {"media": [str(tmp_path / "solo.wav")]}, {})
    with pytest.raises(ValueError):
        server.start_task("nothing", {}, {})


def test_start_task_runs_each_step_alone(tmp_path, monkeypatch):
    started = _capture_jobs(monkeypatch)
    for name in ("IPU.csv", "morpheme.csv", "word.csv", "talk.wav"):
        (tmp_path / name).write_text("x")
    ipu, wav = str(tmp_path / "IPU.csv"), str(tmp_path / "talk.wav")
    server.start_task("morph", {"ipu": [ipu]}, {})
    server.start_task("align", {"ipu": [ipu], "media": [wav]}, {})
    server.start_task("align", {"ipu": [ipu], "morpheme": [str(tmp_path / "morpheme.csv")], "media": [wav]}, {})
    server.start_task("luu", {"word": [str(tmp_path / "word.csv")]}, {})
    server.start_task("export", {"folder": [str(tmp_path)]}, {"export_formats": ["eaf", "nope"]})
    server.start_task("anonymize", {"folder": [str(tmp_path)]}, {"selected": ["k1"]})
    server.start_task("anonymize", {"folder": [str(tmp_path)]},
                      {"selected": [], "spans": [{"start": 1, "end": 2, "targets": ["B"]}]})
    assert [task for task, *_ in started] == ["morph", "align", "align", "luu", "export", "anonymize", "anonymize"]
    assert started[6][2]["spans"] == [{"start": 1, "end": 2, "targets": ["B"]}]
    assert started[1][2]["morpheme"] is None and started[1][2]["audio"] == [wav]
    assert started[2][2]["morpheme"].endswith("morpheme.csv")
    assert started[4][2]["formats"] == ["eaf"]
    assert started[5][2]["selected"] == ["k1"]
    with pytest.raises(ValueError):  # 音声のないアラインメント
        server.start_task("align", {"ipu": [ipu]}, {})
    with pytest.raises(ValueError):
        server.start_task("export", {"folder": [str(tmp_path)]}, {"export_formats": []})
    with pytest.raises(ValueError):
        server.start_task("anonymize", {"folder": [str(tmp_path)]}, {"selected": []})


def test_browse_lists_by_kind(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ("a.wav", "IPU.csv", "note.txt"):
        (tmp_path / name).write_text("x")

    def files(kind):
        listed = server.browse(str(tmp_path), kind)
        assert listed["directories"] == ["sub"]
        return [f["name"] for f in listed["files"]]

    assert files("media") == ["a.wav"]
    assert files("csv") == ["IPU.csv"]
    assert files("folder") == []
    assert [i["ok"] for i in server.check_paths([str(tmp_path / "IPU.csv")], "csv")] == [True]


def _work_dir(tmp_path: Path) -> Path:
    """IPU.csv と音声のある、小さな作業用フォルダを作る。"""
    import numpy as np
    import pandas as pd
    import soundfile as sf

    wav = tmp_path / "talk_mono.wav"
    sf.write(wav, np.zeros(16000 * 4, dtype="float32"), 16000)
    (tmp_path / "recording.json").write_text(
        json.dumps({"mixed_wav": str(wav), "speakers": {}}, ensure_ascii=False), encoding="utf-8"
    )
    pd.DataFrame({
        "filename": ["talk_mono"] * 2,
        "speaker": ["A", "A"],
        "tier": ["IPU_A"] * 2,
        "IPUID": ["000100A", "002000A"],
        "startTime": [0.1, 2.0],
        "endTime": [0.9, 2.8],
        "IPU": ["はい", "そうですね"],
        "confidence": [0.9, 0.3],
        "char_confidences": ["[0.95, 0.9]", "[0.3, 0.9, 0.9, 0.9, 0.9]"],
    }).to_csv(tmp_path / "IPU.csv", index=False, encoding="utf-8_sig")
    return tmp_path


def test_editing_table_reads_ipus_with_confidences(tmp_path):
    data = server.editing_table(str(_work_dir(tmp_path)))
    assert data["dir"] == str(tmp_path.resolve())
    assert data["hidden"] is False
    assert [(row["speaker"], row["start"], row["text"]) for row in data["rows"]] == [
        ("A", 0.1, "はい"), ("A", 2.0, "そうですね"),
    ]
    assert data["rows"][0]["scores"] == [0.95, 0.9]
    assert "eaf" in data["formats"] and data["low_confidence"] == server.LOW_CONFIDENCE


def test_save_editing_renumbers_and_keeps_a_backup(tmp_path):
    import pandas as pd

    folder = _work_dir(tmp_path)
    rows = server.editing_table(str(folder))["rows"]
    rows[1]["text"] = "そうですよね"
    rows.append({"speaker": "B", "start": 3.0, "end": 3.4, "text": "うん"})
    result = server.save_editing({"dir": str(folder), "rows": rows})
    assert Path(result["backup"]).name.startswith("IPU.csv.")
    saved = pd.read_csv(folder / "IPU.csv", encoding="utf-8_sig")
    assert saved["IPU"].tolist() == ["はい", "そうですよね", "うん"]
    # 層と ID は話者と開始時刻から付け直す
    assert saved["tier"].tolist() == ["IPU_A", "IPU_A", "IPU_B"]
    assert saved["IPUID"].tolist() == ["000100A", "002000A", "003000B"]
    # 書き起こしを直した発話は、もとの確率を引き継がない
    assert saved["confidence"].notna().tolist() == [True, False, False]


def test_save_editing_refuses_broken_rows(tmp_path):
    folder = _work_dir(tmp_path)
    with pytest.raises(ValueError, match="話者が空です"):
        server.save_editing({"dir": str(folder), "rows": [{"speaker": " ", "start": 0.0, "end": 1.0, "text": "あ"}]})
    with pytest.raises(ValueError, match="開始と終了の時刻"):
        server.save_editing({"dir": str(folder), "rows": [{"speaker": "A", "start": 2.0, "end": 1.0, "text": "あ"}]})
    with pytest.raises(ValueError):
        server.work_dir("")


def test_work_dir_brings_back_hidden_csv(tmp_path):
    from tranosuke.corpus import HIDDEN_CSV_DIR, _hide_csv

    folder = _work_dir(tmp_path)
    _hide_csv(folder)
    assert not (folder / "IPU.csv").exists()
    # 隠しフォルダそのものを渡しても、出力フォルダを指す
    resolved, hidden = server.work_dir(str(folder / HIDDEN_CSV_DIR), restore=True)
    assert (resolved, hidden) == (folder.resolve(), True)
    assert (folder / "IPU.csv").is_file()


def test_clip_wav_cuts_the_chosen_interval(tmp_path):
    import io

    import soundfile as sf

    folder = _work_dir(tmp_path)
    query = {"dir": [str(folder)], "speaker": ["A"], "start": ["0.1"], "end": ["0.9"]}
    clip = sf.SoundFile(io.BytesIO(server.clip_wav(query)))
    # 前後に 0.1 秒ずつの余白を付ける
    assert clip.samplerate == 16000 and round(len(clip) / clip.samplerate, 2) == 1.0
    whole = sf.SoundFile(io.BytesIO(server.clip_wav({**query, "whole": ["1"]})))
    assert len(whole) > len(clip)
    with pytest.raises(ValueError):
        server.clip_wav({**query, "start": ["9"], "end": ["8"]})


def test_job_knows_the_redo_task():
    from tranosuke.job import JOB_TASKS

    assert "redo" in JOB_TASKS


def test_server_serves_page_and_stops(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import tranosuke.job as job

    monkeypatch.setattr(job, "get_app_paths", lambda: SimpleNamespace(cache_dir=tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    ready = threading.Event()
    holder = {}

    def on_ready(httpd):
        holder["port"] = httpd.server_address[1]
        ready.set()

    thread = threading.Thread(target=server.run, kwargs=dict(port=0, open_browser=False, on_ready=on_ready), daemon=True)
    thread.start()
    assert ready.wait(10)
    base = f"http://127.0.0.1:{holder['port']}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name in ("/", "/app.js", "/icons.js", "/style.css", "/tranosuke-icon.png", "/tranosuke-favicon.png", "/tranosuke-working.gif"):
        assert opener.open(base + name).status == 200
    assert json.loads(opener.open(base + "/api/job").read()) == {"job": None}
    request = urllib.request.Request(base + "/api/shutdown", data=b"{}", headers={"Content-Type": "application/json"})
    assert json.loads(opener.open(request).read()) == {"stopping": True}
    thread.join(5)
    assert not thread.is_alive()


def test_byte_range_for_audio_seeking():
    assert server._byte_range(None, 100) is None
    assert server._byte_range("bytes=0-", 100) == (0, 99)
    assert server._byte_range("bytes=10-19", 100) == (10, 19)
    assert server._byte_range("bytes=90-200", 100) == (90, 99)
    assert server._byte_range("bytes=-10", 100) == (90, 99)
    with pytest.raises(ValueError):
        server._byte_range("bytes=100-", 100)


def test_data_dir_follows_tranosuke_home(tmp_path, monkeypatch):
    from tranosuke.config import default_data_dir, get_app_paths

    monkeypatch.setenv("TRANOSUKE_HOME", str(tmp_path / "work"))
    assert default_data_dir() == (tmp_path / "work").resolve()
    assert get_app_paths().models_dir == (tmp_path / "work" / "models").resolve()


def test_pydomino_problem_names_the_github_source(monkeypatch):
    import importlib.util

    from tranosuke import alignment

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert "DwangoMediaVillage/pydomino" in alignment.pydomino_problem()
    with pytest.raises(ValueError, match="pydomino"):
        server._check_alignment_ready("corpus")
    server._check_alignment_ready("morph")  # アラインメントをしない処理は止めない


def test_interrupted_download_leaves_no_file(tmp_path, monkeypatch):
    from tranosuke import utils

    class Response:
        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"half"
            raise ConnectionError("cut")

    monkeypatch.setattr(utils.requests, "get", lambda *args, **kwargs: Response())
    with pytest.raises(ConnectionError):
        utils.download_file("https://example.invalid/a.zip", tmp_path / "a.zip")
    assert list(tmp_path.iterdir()) == []
