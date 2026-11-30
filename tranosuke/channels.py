"""複数チャンネルの録音が、どういう録り方かを判定する。

- mono: 1 チャンネル。
- duplicate: 同じ音を複数のチャンネルに入れたもの（カメラの音声などで多い）。1 チャンネルにして扱う。
- shared: 同じ場所に置いた複数のマイク（ステレオマイク、会場の録音機など）。混ぜて 1 チャンネルにし、話者分離を使う。
- per_speaker: 1 人 1 マイク（ピンマイクなど）。チャンネルごとに話者が決まるので、話者分離の代わりに
  チャンネルごとに発話を検出し、ほかの人の声の回り込みを取り除いて使う。

判定の目安（2026-11 に、1 人 1 マイクの会話・カメラの音声・会場の録音機の音声で測ったもの）:
1 人 1 マイクでは、チャンネル間の波形の相関はほぼ 0 で、話している人のマイクがほかより 6〜16 dB 大きい
（50 ms ごとの音量で、最も大きいチャンネルと 2 番目の差の中央値）。同じ場所の複数マイクでは相関が 0.7〜0.9 台、
差は 1〜3 dB 程度。複製では差の信号がほぼ 0 になる。
同じ場所の複数マイクを 1 人 1 マイクと誤ると結果が大きく崩れる（逆は従来どおり混ぜて話者分離するだけ）ので、
1 人 1 マイクの判定は控えめにしている。
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ANALYSIS_SAMPLE_RATE = 16000
# 判定に使う長さの上限（秒）。長い録音でも先頭からこの長さだけ読む
ANALYSIS_SECONDS = 600
FRAME_SECONDS = 0.05
# 音のあるフレーム: 最も大きいチャンネルの音量が、上位 5% の音量から ACTIVE_RANGE_DB 以内
ACTIVE_RANGE_DB = 35.0
# 差の信号がこれより小さければ、同じ音の複製とみなす（2 チャンネルの平均の大きさに対する dB）
DUPLICATE_DIFF_DB = -40.0
# 1 人 1 マイクとみなす、最も大きいチャンネルと 2 番目の差の中央値（dB）
PER_SPEAKER_MEDIAN_DELTA_DB = 4.0
# あるチャンネルが「優勢」なフレーム: 2 番目より DOMINANT_DELTA_DB 以上大きい
DOMINANT_DELTA_DB = 6.0
# 優勢なフレームの割合がこれ以上のチャンネルを「話している人のマイク」とみなす
DOMINANT_MIN_RATIO = 0.02
# 優勢なフレームの割合の合計がこれ以上でも 1 人 1 マイクとみなす。マイクを付けていない人の声が全部のマイクに
# 同じくらい入る録音（5 人のうち 2 人だけマイクを付けたなど）では、差の中央値が小さくなるため。
# 同じ場所の複数マイクでは合計が 0.01 未満だった
PER_SPEAKER_MIN_DOMINANT_TOTAL = 0.2

LAYOUT_DESCRIPTIONS = {
    "mono": "1チャンネル",
    "duplicate": "同じ音の複製（1チャンネルとして扱います）",
    "shared": "同じ場所の複数マイク（混ぜて話者分離します）",
    "per_speaker": "1人1マイク（チャンネルごとに書き起こします）",
}


@dataclass(frozen=True)
class ChannelLayout:
    kind: str
    n_channels: int
    # 判定に使った値（表示・記録用）
    median_delta_db: float = 0.0
    dominant_ratios: list[float] = field(default_factory=list)
    max_correlation: float = 0.0
    min_diff_db: float = 0.0

    @property
    def description(self) -> str:
        return LAYOUT_DESCRIPTIONS[self.kind]

    @property
    def speaker_channels(self) -> list[int]:
        """1 人 1 マイクのとき、話している人がいるチャンネル（0 始まり）。"""
        return [index for index, ratio in enumerate(self.dominant_ratios) if ratio >= DOMINANT_MIN_RATIO]


def _read_analysis_audio(path: str | Path) -> np.ndarray:
    info = sf.info(str(path))
    frames = int(min(info.duration, ANALYSIS_SECONDS) * info.samplerate)
    audio, sample_rate = sf.read(str(path), frames=frames, dtype="float32", always_2d=True)
    if sample_rate != ANALYSIS_SAMPLE_RATE:
        divisor = np.gcd(int(sample_rate), ANALYSIS_SAMPLE_RATE)
        audio = resample_poly(audio, ANALYSIS_SAMPLE_RATE // divisor, int(sample_rate) // divisor, axis=0)
    return audio.astype(np.float32, copy=False)


def analyze_channel_layout(audio: np.ndarray | str | Path) -> ChannelLayout:
    """録り方を判定する。audio は (サンプル数, チャンネル数) の配列（16 kHz）か、音声ファイルのパス。"""
    if not isinstance(audio, np.ndarray):
        audio = _read_analysis_audio(audio)
    if audio.ndim == 1:
        audio = audio[:, None]
    n_channels = audio.shape[1]
    if n_channels == 1:
        return ChannelLayout("mono", 1)

    audio = audio.astype(np.float64)
    power = np.mean(audio**2, axis=0) + 1e-12
    correlations, diffs = [], []
    for i in range(n_channels):
        for j in range(i + 1, n_channels):
            diff = np.mean((audio[:, i] - audio[:, j]) ** 2)
            diffs.append(10 * np.log10(diff / (0.5 * (power[i] + power[j])) + 1e-12))
            if np.std(audio[:, i]) > 0 and np.std(audio[:, j]) > 0:
                correlations.append(float(np.corrcoef(audio[:, i], audio[:, j])[0, 1]))
    max_correlation = max(correlations, default=1.0)
    if max(diffs) < DUPLICATE_DIFF_DB:
        return ChannelLayout("duplicate", n_channels, max_correlation=max_correlation, min_diff_db=float(min(diffs)))

    frame = int(ANALYSIS_SAMPLE_RATE * FRAME_SECONDS)
    n_frames = len(audio) // frame
    if n_frames == 0:
        return ChannelLayout("shared", n_channels, max_correlation=max_correlation, min_diff_db=float(min(diffs)))
    frames = audio[: n_frames * frame].reshape(n_frames, frame, n_channels)
    level_db = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-12)
    loudest = level_db.max(axis=1)
    active = loudest > np.percentile(loudest, 95) - ACTIVE_RANGE_DB
    ordered = np.sort(level_db[active], axis=1)
    delta = ordered[:, -1] - ordered[:, -2]
    winner = level_db[active].argmax(axis=1)
    dominant_ratios = [float(np.mean((winner == c) & (delta > DOMINANT_DELTA_DB))) for c in range(n_channels)]
    median_delta = float(np.median(delta)) if len(delta) else 0.0
    n_dominant = sum(ratio >= DOMINANT_MIN_RATIO for ratio in dominant_ratios)
    separated = median_delta >= PER_SPEAKER_MEDIAN_DELTA_DB or sum(dominant_ratios) >= PER_SPEAKER_MIN_DOMINANT_TOTAL
    kind = "per_speaker" if n_dominant >= 2 and separated else "shared"
    return ChannelLayout(
        kind,
        n_channels,
        median_delta_db=median_delta,
        dominant_ratios=dominant_ratios,
        max_correlation=max_correlation,
        min_diff_db=float(min(diffs)),
    )
