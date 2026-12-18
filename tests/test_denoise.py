"""ノイズ除去（MossFormerGAN と afftdn2）と回り込み除去の試験。

    pytest tests/test_denoise.py                      # ffmpeg だけで終わる試験
    TRANOSUKE_RUN_SLOW=1 pytest tests/test_denoise.py # MossFormerGAN（重みの取得と推論）も試す
"""

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tranosuke.denoise import (
    AFFTDN_FILTER,
    DENOISE_SAMPLE_RATE,
    LIMIT_DB,
    METHODS,
    denoise_array_afftdn2,
    denoise_media,
    measure_filter_delay,
    select_method,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_WAV = REPO_ROOT / "sample" / "sample.wav"
RUN_SLOW = os.environ.get("TRANOSUKE_RUN_SLOW") == "1"


def test_method_is_chosen_by_device():
    assert select_method("cpu") == "afftdn2"
    assert select_method("cuda") == "mossformergan"
    assert select_method("mps") == "mossformergan"
    assert select_method("auto") in METHODS


def test_afftdn2_settings_are_the_ones_we_evaluated():
    """2026-12-02 に決めた設定（高域通過 4 次 ＋ nf -30dB）から勝手に変わっていないこと。"""
    assert AFFTDN_FILTER == "highpass=f=60:poles=2,highpass=f=60:poles=2,afftdn=nr=12:nf=-30:tn=1"
    assert LIMIT_DB == 12.0
    assert DENOISE_SAMPLE_RATE == 16000


def test_filter_delay_is_measured_and_undone():
    """ffmpeg の版によって afftdn は出力が遅れる。遅れを測って戻せていること。"""
    delay = measure_filter_delay()
    assert -2000 < delay < 2000  # 100ms 以上ずれるなら設定か ffmpeg がおかしい

    sr = DENOISE_SAMPLE_RATE
    impulse = np.zeros(2 * sr, dtype=np.float32)
    impulse[sr] = 0.5
    processed = denoise_array_afftdn2(impulse, sr)
    assert len(processed) == len(impulse)
    # 遅れを戻したあとのピークは、元のインパルスとほぼ同じ位置にある
    assert abs(int(np.argmax(np.abs(processed))) - sr) <= 2


def test_afftdn2_reduces_a_hum(tmp_path):
    """50Hz のハムを足した音声で、雑音だけの区間が静かになること。"""
    sr = DENOISE_SAMPLE_RATE
    length = 3 * sr
    time = np.arange(length) / sr
    hum = (0.02 * np.sin(2 * np.pi * 50 * time)).astype(np.float32)
    processed = denoise_array_afftdn2(hum, sr)
    before = float(np.sqrt((hum[sr:] ** 2).mean()))
    after = float(np.sqrt((processed[sr:] ** 2).mean()))
    assert 20 * np.log10(after / before) < -10


@pytest.mark.skipif(not SAMPLE_WAV.exists(), reason="sample.wav がない")
def test_denoise_media_writes_16k_mono(tmp_path):
    output = denoise_media(SAMPLE_WAV, output_dir=tmp_path, method="afftdn2")
    assert output.exists() and output.name == "denoise_af2_" + SAMPLE_WAV.name
    info = sf.info(str(output))
    assert info.samplerate == DENOISE_SAMPLE_RATE and info.channels == 1


@pytest.mark.skipif(not (RUN_SLOW and SAMPLE_WAV.exists()), reason="TRANOSUKE_RUN_SLOW=1 のときだけ")
def test_mossformergan_runs_and_keeps_length():
    from tranosuke.denoise import denoise_array_mossformergan

    audio, sr = sf.read(str(SAMPLE_WAV), dtype="float32", always_2d=True)
    audio = audio[: 12 * sr, 0]  # 10 秒を超えるので、区切って処理する道も通る
    processed = denoise_array_mossformergan(audio, "cpu")
    assert len(processed) == len(audio)
    assert np.isfinite(processed).all() and np.abs(processed).max() <= 0.999
