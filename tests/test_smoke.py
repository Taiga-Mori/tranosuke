"""
とらのすけのスモークテスト。

    pytest tests                         # 数秒で終わる基本テスト
    TRANOSUKE_RUN_SLOW=1 pytest tests    # sample.wav でコーパス一括作成まで実行（HFトークンが必要）
"""

import os
from pathlib import Path

import pandas as pd
import pytest
import soundfile as sf

from tranosuke.config import get_app_paths, read_user_config
from tranosuke.media import convert_media_to_wavs


REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_WAV = REPO_ROOT / "sample" / "sample.wav"
SAMPLE_MP4 = REPO_ROOT / "sample" / "sample_mp4.mp4"


def test_base_dir_does_not_depend_on_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert get_app_paths().base_dir == REPO_ROOT


def test_convert_stereo_wav(tmp_path):
    result = convert_media_to_wavs(SAMPLE_WAV, output_dir=tmp_path)

    mono_info = sf.info(str(result.mixed_mono_wav))
    assert mono_info.channels == 1
    assert mono_info.samplerate == 16000
    assert [path.name for path in result.channel_wavs] == ["sample_ch1.wav", "sample_ch2.wav"]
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
@pytest.mark.skipif(not read_user_config().get("HUGGINGFACE_ACCESS_TOKEN"), reason="HFトークンが未設定")
def test_build_corpus(tmp_path):
    from tranosuke.config import initialize_app
    from tranosuke.corpus import build_corpus

    initialize_app()
    result = build_corpus(SAMPLE_WAV, output_dir=tmp_path, model_name="tiny")

    expected_columns = {
        result.ipu_csv: "filename,speaker,tier,IPUID,startTime,endTime,IPU",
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
