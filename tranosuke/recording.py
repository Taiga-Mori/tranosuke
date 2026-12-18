"""入力の録音を、書き起こしとアラインメントに渡せる形にそろえる。

録り方（RECORDING_MODES）によって、次のどちらかにする。
- 全員を混ぜた 1 本の音声（mixed_wav）を、話者分離して書き起こす。
- 1 人 1 マイクの音声（speaker_wavs）を、話者ごとに書き起こす（話者分離は使わない）。
  ほかの人の声の回り込みを取り除き（remove_bleed）、必要ならノイズを除去する（順序はこの通りに固定）。
"""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from tranosuke.channels import ChannelLayout, analyze_channel_layout

ProgressCallback = Callable[[float, str], None]

# 利用者が選ぶ録り方。auto は自動で判定する
RECORDING_MODES = {
    "auto": "自動で判定する",
    "mixed": "全員を1本の音声で録った（混ぜて話者分離する）",
    "channels": "1つのファイルの各チャンネルが1人ずつのマイク",
    "files": "話者ごとに別々のファイル",
}


@dataclass
class PreparedRecording:
    name: str
    output_dir: Path
    # 全員を混ぜた音声（話者分離に使う。1 人 1 マイクのときも、全体を聞くための参考として作る）
    mixed_wav: Path
    # 1 人 1 マイクのときの、話者ごとの音声（回り込みの除去・ノイズ除去のあと）。空なら mixed_wav を話者分離する
    speaker_wavs: list[Path] = field(default_factory=list)
    speaker_names: list[str] = field(default_factory=list)
    layout: ChannelLayout | None = None
    # 変換で作った元の wav（チャンネルごと、ファイルごと）
    source_wavs: list[Path] = field(default_factory=list)

    @property
    def per_speaker(self) -> bool:
        return bool(self.speaker_wavs)

    def alignment_audio(self) -> Path | dict[str, Path]:
        """アラインメントに使う音声（1 人 1 マイクなら話者ごと）。"""
        if self.per_speaker:
            return dict(zip(self.speaker_names, self.speaker_wavs))
        return self.mixed_wav


def speaker_name(index: int) -> str:
    """0 → A、1 → B、… 25 → Z、26 → AA。"""
    name = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(ord("A") + remainder) + name
    return name


# ファイル名の末尾の話者の札（_A・-B・_1・_IC01・_ch1・_spk2 など）
_SPEAKER_TAG = re.compile(r"[-_. ](?:[A-Za-z]|\d{1,2}|[A-Za-z]{1,4}\d{1,3})$")


def _common_name(paths: list[Path]) -> str:
    """話者ごとのファイル名の共通部分（chiba0132-A.wav, chiba0132-B.wav → chiba0132。
    C002_008_IC01.wav, C002_008_IC02.wav → C002_008。話者の札を先に除いてから共通部分を取る）。"""
    prefix = os.path.commonprefix([_SPEAKER_TAG.sub("", path.stem) for path in paths]).rstrip("-_. ")
    return prefix or paths[0].stem


def _mix_wavs(paths: list[Path], output_path: Path) -> Path:
    """話者ごとの音声を足して 1 本にする（長さは最も短いものにそろえ、サンプリング周波数は最初のものに合わせる）。"""
    signals, sample_rate = [], None
    for path in paths:
        audio, rate = sf.read(str(path), dtype="float64", always_2d=True)
        audio = audio.mean(axis=1)
        if sample_rate is None:
            sample_rate = rate
        elif rate != sample_rate:
            divisor = np.gcd(int(rate), int(sample_rate))
            audio = resample_poly(audio, int(sample_rate) // divisor, int(rate) // divisor)
        signals.append(audio)
    length = min(len(signal) for signal in signals)
    mixed = np.sum([signal[:length] for signal in signals], axis=0)
    peak = np.max(np.abs(mixed)) if length else 0.0
    if peak > 0.99:
        mixed = mixed * (0.99 / peak)
    sf.write(str(output_path), mixed.astype(np.float32), sample_rate, subtype="PCM_16")
    return output_path


def _stack_for_analysis(paths: list[Path]) -> np.ndarray:
    from tranosuke.channels import _read_analysis_audio

    signals = [_read_analysis_audio(path)[:, 0] for path in paths]
    length = min(len(signal) for signal in signals)
    return np.stack([signal[:length] for signal in signals], axis=1) if length else np.zeros((0, len(paths)))


def prepare_recording(
    inputs: str | Path | list[str | Path],
    mode: str = "auto",
    output_dir: str | Path | None = None,
    remove_bleed: bool = True,
    denoise: bool = False,
    denoise_device: str = "auto",
    normalize_volume: bool = False,
    progress_callback: ProgressCallback | None = None,
) -> PreparedRecording:
    """入力を wav に変換し、録り方に応じて書き起こし用の音声をそろえる。

    inputs は 1 つのファイル、または話者ごとのファイルのリスト（mode="files"）。
    """
    from tranosuke.media import convert_media_to_wavs, normalize_wav_volume

    def report(value: float, message: str) -> None:
        if progress_callback is not None:
            progress_callback(max(0.0, min(1.0, value)), message)

    if mode not in RECORDING_MODES:
        raise ValueError(f"録り方は {' / '.join(RECORDING_MODES)} のどれかです（{mode}）")
    paths = [Path(path).expanduser().resolve() for path in (inputs if isinstance(inputs, (list, tuple)) else [inputs])]
    if len(paths) > 1 and mode not in ("auto", "files"):
        raise ValueError("ファイルを複数指定したときは、録り方を「話者ごとに別々のファイル」（files）にしてください")
    if mode == "files" and len(paths) < 2:
        raise ValueError("「話者ごとに別々のファイル」では、話者ごとのファイルを 2 つ以上指定してください")

    report(0.0, "wavへ変換しています")
    layout = None
    if len(paths) > 1:
        conversions = [convert_media_to_wavs(path, output_dir=output_dir, split_channels=False) for path in paths]
        source_wavs = [conversion.mixed_mono_wav for conversion in conversions]
        name = _common_name(paths)
        target_dir = source_wavs[0].parent
        mixed_wav = _mix_wavs(source_wavs, target_dir / f"{name}_mono.wav")
        candidate_wavs = source_wavs
        per_speaker = True
    else:
        conversion = convert_media_to_wavs(paths[0], output_dir=output_dir, split_channels=True)
        name = paths[0].stem
        target_dir = conversion.mixed_mono_wav.parent
        mixed_wav = conversion.mixed_mono_wav
        source_wavs = list(conversion.channel_wavs)
        candidate_wavs = source_wavs
        if mode == "channels":
            if len(source_wavs) < 2:
                raise ValueError(f"{paths[0].name} は 1 チャンネルなので、チャンネルごとには書き起こせません")
            per_speaker = True
        elif mode == "mixed" or len(source_wavs) < 2:
            per_speaker = False
        else:
            report(0.1, "チャンネルの録り方を調べています")
            layout = analyze_channel_layout(_stack_for_analysis(source_wavs))
            per_speaker = layout.kind == "per_speaker"
            report(0.15, f"録り方の判定: {layout.description}")

    speaker_wavs: list[Path] = []
    speaker_names: list[str] = []
    if per_speaker:
        speaker_wavs = list(candidate_wavs)
        speaker_names = [speaker_name(index) for index in range(len(speaker_wavs))]
        if remove_bleed:
            from tranosuke.bleed import remove_bleed as run_bleed_removal

            report(0.2, "回り込みを取り除いています")
            speaker_wavs = run_bleed_removal(speaker_wavs, output_dir=target_dir)
    if denoise:
        from tranosuke.denoise import METHODS, denoise_media, select_method

        method = select_method(denoise_device)
        report(0.7, f"ノイズを取り除いています（{METHODS[method]}）")
        if per_speaker:
            speaker_wavs = [Path(denoise_media(path, device=denoise_device)) for path in speaker_wavs]
        else:
            mixed_wav = Path(denoise_media(mixed_wav, device=denoise_device))
    if normalize_volume:
        report(0.9, "音量をそろえています")
        for path in speaker_wavs or [mixed_wav]:
            normalize_wav_volume(path)
    prepared = PreparedRecording(
        name=name,
        output_dir=target_dir,
        mixed_wav=Path(mixed_wav),
        speaker_wavs=speaker_wavs,
        speaker_names=speaker_names,
        layout=layout,
        source_wavs=source_wavs,
    )
    _save_recording_info(prepared, inputs=paths, mode=mode, remove_bleed=remove_bleed, denoise=denoise)
    report(1.0, "音声の準備ができました")
    return prepared


RECORDING_INFO_FILE = "recording.json"


def _save_recording_info(prepared: PreparedRecording, inputs: list[Path], mode: str, remove_bleed: bool, denoise: bool) -> None:
    """どう録った音声として扱ったかを、作業用フォルダの recording.json に残す（あとで確認できるように）。"""
    layout = prepared.layout
    info = {
        "inputs": [str(path) for path in inputs],
        "mode": mode,
        "mode_label": RECORDING_MODES[mode],
        "per_speaker": prepared.per_speaker,
        "detected": None
        if layout is None
        else {
            "kind": layout.kind,
            "description": layout.description,
            "n_channels": layout.n_channels,
            "median_delta_db": round(layout.median_delta_db, 2),
            "dominant_ratios": [round(ratio, 4) for ratio in layout.dominant_ratios],
            "max_correlation": round(layout.max_correlation, 4),
        },
        "bleed_removed": prepared.per_speaker and remove_bleed,
        "denoised": denoise,
        "mixed_wav": str(prepared.mixed_wav),
        "speakers": {name: str(path) for name, path in zip(prepared.speaker_names, prepared.speaker_wavs)},
    }
    with open(prepared.output_dir / RECORDING_INFO_FILE, "w", encoding="utf-8") as file:
        json.dump(info, file, indent=1, ensure_ascii=False)


def describe_recording_info(output_dir: str | Path) -> str | None:
    """recording.json を、画面に出す 1 行の説明にする（無ければ None）。"""
    path = Path(output_dir) / RECORDING_INFO_FILE
    if not path.exists():
        return None
    info = json.loads(path.read_text(encoding="utf-8"))
    if info["per_speaker"]:
        text = f"1人1マイクとして話者ごとに書き起こしました（話者 {'・'.join(info['speakers'])}）"
        text += "。回り込みを取り除きました" if info["bleed_removed"] else "。回り込みは取り除いていません"
    else:
        text = "全員の音声を混ぜて話者分離しました"
    if info["mode"] == "auto" and info["detected"]:
        text += f"（自動判定: {info['detected']['description']}）"
    return text
