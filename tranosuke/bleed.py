"""1 人 1 マイクの録音から、ほかの人の声の回り込みを取り除く（MaAI の bleed のオフライン版を使う）。"""

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf

from tranosuke.third_party.maai_bleed import DEFAULTS, process_session

BLEED_SAMPLE_RATE = DEFAULTS["sr"]


def _to_int16(audio: np.ndarray) -> np.ndarray:
    return np.clip(np.round(audio * 32767), -32768, 32767).astype(np.int16)


def remove_bleed(
    channel_wavs: list[str | Path],
    output_dir: str | Path | None = None,
    suffix: str = "_clean",
    progress_callback: Callable[[float, str], None] | None = None,
    **params,
) -> list[Path]:
    """同時に録った話者ごとの wav（2 本以上）から回り込みを取り除き、<元の名前><suffix>.wav（16 kHz）に書く。

    params は MaAI の bleed の設定（DEFAULTS）を上書きする。処理の記録は <最初の名前>_bleed_log.json に残す。
    """
    paths = [Path(path).expanduser().resolve() for path in channel_wavs]
    if len(paths) < 2:
        raise ValueError("回り込みの除去には 2 本以上のマイクの音声が必要です")
    target_dir = Path(output_dir).expanduser().resolve() if output_dir else paths[0].parent
    target_dir.mkdir(parents=True, exist_ok=True)

    if progress_callback:
        progress_callback(0.0, "回り込みを取り除いています")
    mics, sample_rate = [], None
    for path in paths:
        audio, rate = sf.read(str(path), dtype="float64", always_2d=True)
        if sample_rate is None:
            sample_rate = rate
        elif rate != sample_rate:
            raise ValueError(f"サンプリング周波数がそろっていません: {paths[0].name} は {sample_rate} Hz、{path.name} は {rate} Hz")
        mics.append(audio[:, 0])
    outputs, log = process_session(mics, sample_rate, **params)

    cleaned = []
    for path, output in zip(paths, outputs):
        out_path = target_dir / f"{path.stem}{suffix}.wav"
        sf.write(str(out_path), _to_int16(output), BLEED_SAMPLE_RATE, subtype="PCM_16")
        cleaned.append(out_path)
    log.update(inputs=[str(path) for path in paths], input_sr=sample_rate)
    with open(target_dir / f"{paths[0].stem}_bleed_log.json", "w", encoding="utf-8") as file:
        json.dump(log, file, indent=1, ensure_ascii=False, default=float)
    if progress_callback:
        progress_callback(1.0, "回り込みを取り除きました")
    return cleaned
