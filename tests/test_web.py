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


def test_hide_csv_keeps_exported_files(tmp_path):
    for name in ("IPU.csv", "word.csv", "stats_summary.csv", "talk.eaf"):
        (tmp_path / name).write_text("x")
    hidden = _hide_csv(tmp_path, exclude={tmp_path / "stats_summary.csv"})
    assert hidden == tmp_path / HIDDEN_CSV_DIR
    assert sorted(p.name for p in hidden.iterdir()) == ["IPU.csv", "word.csv"]
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["stats_summary.csv", "talk.eaf"]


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


def test_add_recordings_makes_one_job_per_recording(tmp_path, monkeypatch):
    import tranosuke.job_queue as job_queue

    monkeypatch.setattr(job_queue, "queue_dir", lambda: _queue(tmp_path / "queue"))
    monkeypatch.setattr(job_queue, "start_worker", lambda: 0)
    for name in ("talk_A.wav", "talk_B.wav", "solo.wav"):
        (tmp_path / name).write_bytes(b"")
    jobs = server.add_recordings(
        [[str(tmp_path / "talk_A.wav"), str(tmp_path / "talk_B.wav")], [str(tmp_path / "solo.wav")]],
        {"output_dir": str(tmp_path / "out"), "formats": ["csv", "eaf"]},
    )
    assert [Path(job["options"]["output_dir"]).name for job in jobs] == ["talk", "solo"]
    # 話者ごとのファイルが 2 本以上なら、録り方はいつも「話者ごとのファイル」
    assert [job["options"]["recording_mode"] for job in jobs] == ["files", "auto"]
    with pytest.raises(ValueError):
        server.add_recordings([[str(tmp_path / "missing.wav")]], {})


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
    _hide_csv(folder, exclude=set())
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


def test_queue_knows_the_redo_task():
    from tranosuke.job_queue import JOB_TASKS

    assert "redo" in JOB_TASKS


def _queue(path: Path) -> Path:
    (path / "jobs").mkdir(parents=True, exist_ok=True)
    (path / "logs").mkdir(parents=True, exist_ok=True)
    return path


def test_server_serves_page_and_stops(monkeypatch):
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
    for name in ("/", "/app.js", "/icons.js", "/style.css", "/tranosuke-icon.png"):
        assert opener.open(base + name).status == 200
    request = urllib.request.Request(base + "/api/shutdown", data=b"{}", headers={"Content-Type": "application/json"})
    assert json.loads(opener.open(request).read()) == {"stopping": True}
    thread.join(5)
    assert not thread.is_alive()
