"""ノイズ除去: エアコン・換気扇・録音機のサーという音・電源のハムなど、ずっと同じように鳴っている音（定常ノイズ）を小さくする。

使える計算機に合わせて 2 つの方法を使い分ける。

- GPU（CUDA）か Apple の MPS があるとき: **MossFormerGAN**（ClearerVoice-Studio の MossFormerGAN_SE_16K）に
  **上限 12dB** を付けたもの。上限は消しすぎないための仕掛けで、強調した音に元の音を 10^(-12/20) 倍して足し戻す。
  こうすると雑音は最大 12dB までしか下がらないかわりに、遠くの小さな声や相づちが消えない。
  2026-12 の比較（Chiba3Party・CEJC の実録音と合成音）で、書き起こしを悪くせずに定常ノイズを
  約 12dB 減らせたのはこの形だけだった。CEJC 全体の F0 抽出にも同じ設定を使っている。
- CPU だけのとき: **afftdn2**（ffmpeg のフィルタ）。MossFormerGAN は CPU では実時間比 4.4 と遅すぎる。
  afftdn2 = 60Hz の高域通過を 2 回（4 次。2 次だけでは 50Hz のハムがほとんど落ちない）＋
  afftdn（減らす量の上限 12dB、ノイズの大きさの初期値 −30dB、大きさの変化を追いかける）。
  ffmpeg の版によっては afftdn の出力が遅れる（9.1 では 25ms）ので、処理のたびにインパルスで遅れを測って戻す。

どちらも 16kHz モノラルで処理する（書き起こし・回り込み除去と同じ）。
回り込み除去といっしょに使うときは、**回り込み除去を先**にかける（非線形のノイズ除去を先にかけると、
回り込み除去の遅れの推定が狂う）。

書き起こしの前に既定ではかけない。2026-12 の評価では、ノイズ除去をかけても書き起こしは良くならなかった
（上限 12dB の MossFormerGAN で「前処理なしと区別できない」、afftdn2 は条件によって 1〜2 ポイント悪化）。
雑音がとても大きくて発話の検出すらできないときや、F0・句末の音調を見たいときに使う。
"""

import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf

from tranosuke.config import detect_device
from tranosuke.media import _resolve_ffmpeg, _run_subprocess, convert_media_to_wavs

# ノイズ除去はすべて 16kHz モノラルで行う（MossFormerGAN が 16kHz、回り込み除去の出力も 16kHz）
DENOISE_SAMPLE_RATE = 16000
# ノイズを取り除いた音声の名前に付ける印（回り込み除去は debleed_）。手法ごとに 3 文字の印を続ける
DENOISE_PREFIX = "denoise_"
METHOD_TAGS = {"mossformergan": "mfg", "afftdn2": "af2"}
# 雑音を減らす量の上限（dB）。MossFormerGAN は足し戻し、afftdn は afftdn 自身の nr で効かせる
LIMIT_DB = 12.0
# afftdn2 の設定（2026-12-02 に決めたもの）
AFFTDN_FILTER = "highpass=f=60:poles=2,highpass=f=60:poles=2,afftdn=nr=12:nf=-30:tn=1"
# MossFormerGAN の重み（Apache-2.0）
GAN_REPO = "alibabasglab/MossFormerGAN_SE_16K"
GAN_WEIGHT_FILE = "last_best_checkpoint.pt"
# ClearerVoice-Studio の推論の設定（config/inference/MossFormerGAN_SE_16K.yaml と同じ）
GAN_WIN_LEN = 400
GAN_WIN_INC = 100
GAN_FFT_LEN = 400
GAN_DECODE_WINDOW_S = 10.0

METHODS = {
    "mossformergan": "MossFormerGAN（上限 12dB）",
    "afftdn2": "afftdn2（ffmpeg のフィルタ）",
}

ProgressCallback = Callable[[float, str], None]


def select_method(device: str = "auto") -> str:
    """使う計算機から方法を決める。GPU・MPS があれば MossFormerGAN、なければ afftdn2。"""
    resolved = detect_device() if device in ("auto", "", None) else device
    return "afftdn2" if resolved == "cpu" else "mossformergan"


# ---------------------------------------------------------------- afftdn2（CPU）

def _ffmpeg_filter(audio: np.ndarray, sample_rate: int, filter_string: str) -> np.ndarray:
    """ffmpeg のフィルタを 1 次元の音声にかけて返す（32bit float の wav を経由する）。"""
    with tempfile.TemporaryDirectory() as temp_dir:
        src = Path(temp_dir) / "in.wav"
        dst = Path(temp_dir) / "out.wav"
        sf.write(str(src), audio, sample_rate, subtype="FLOAT")
        command = [
            _resolve_ffmpeg(), "-nostdin", "-v", "error", "-y", "-i", str(src),
            "-af", filter_string, "-c:a", "pcm_f32le", str(dst),
        ]
        try:
            _run_subprocess(command)
        except subprocess.CalledProcessError as error:
            raise RuntimeError(f"ノイズ除去（ffmpeg）に失敗しました:\n{error.stderr}") from error
        processed, _ = sf.read(str(dst), dtype="float32")
    return processed


_DELAY_CACHE: dict[tuple[str, str, int], int] = {}


def measure_filter_delay(sample_rate: int = DENOISE_SAMPLE_RATE, filter_string: str = AFFTDN_FILTER) -> int:
    """フィルタの遅れを標本の数で測る。2 秒の無音の真ん中にインパルスを置いて通し、ピークの位置のずれを見る。

    ffmpeg の版によって afftdn の遅れが違う（4.4 は 0、9.1 は 25ms）ため、固定の値は埋め込まない。
    同じ ffmpeg・同じ設定での結果はプロセスの中で覚えておく。
    """
    ffmpeg = _resolve_ffmpeg()
    key = (ffmpeg, filter_string, sample_rate)
    if key not in _DELAY_CACHE:
        impulse = np.zeros(2 * sample_rate, dtype=np.float32)
        impulse[sample_rate] = 0.5
        processed = _ffmpeg_filter(impulse, sample_rate, filter_string)
        _DELAY_CACHE[key] = int(np.argmax(np.abs(processed))) - sample_rate
    return _DELAY_CACHE[key]


def denoise_array_afftdn2(audio: np.ndarray, sample_rate: int = DENOISE_SAMPLE_RATE) -> np.ndarray:
    """afftdn2 をかけて、フィルタの遅れを戻した音声を返す（長さは入力と同じ）。"""
    processed = _ffmpeg_filter(audio.astype(np.float32), sample_rate, AFFTDN_FILTER)
    delay = measure_filter_delay(sample_rate)
    if delay > 0:
        processed = np.concatenate([processed[delay:], np.zeros(delay, dtype=np.float32)])
    elif delay < 0:
        processed = np.concatenate([np.zeros(-delay, dtype=np.float32), processed[:delay]])
    if len(processed) < len(audio):
        processed = np.pad(processed, (0, len(audio) - len(processed)))
    return processed[: len(audio)]


# ---------------------------------------------------------------- MossFormerGAN（GPU・MPS）

_GAN_MODELS: dict[str, object] = {}


def _load_gan_model(device: str):
    """MossFormerGAN を読み込む（計算機ごとに 1 回だけ）。重みは初めて使うときに自動で落とす。"""
    import torch

    if device not in _GAN_MODELS:
        from tranosuke.config import ensure_mossformergan_weights
        from tranosuke.third_party.mossformer_gan_se.generator import SyncANet

        model = SyncANet(num_channel=64, num_features=GAN_FFT_LEN // 2 + 1)
        checkpoint = torch.load(str(ensure_mossformergan_weights()), map_location="cpu", weights_only=True)
        state = checkpoint.get("model", checkpoint)
        model.load_state_dict({key.replace("module.", ""): value for key, value in state.items()})
        _GAN_MODELS[device] = model.to(device).eval()
    return _GAN_MODELS[device]


def _power_compress(spec):
    """振幅を 0.3 乗に縮める（学習時と同じ）。複素数を使わずに書いてあるので MPS でも動く。"""
    import torch

    real, imag = spec[..., 0], spec[..., 1]
    magnitude = torch.sqrt(real * real + imag * imag).clamp_min(1e-12)
    scale = magnitude ** (0.3 - 1.0)
    return torch.stack([real * scale, imag * scale], 1)


def _power_uncompress(real, imag):
    """_power_compress の逆（振幅を 1/0.3 乗に戻す）。"""
    import torch

    magnitude = torch.sqrt(real * real + imag * imag).clamp_min(1e-12)
    scale = magnitude ** (1.0 / 0.3 - 1.0)
    return torch.stack([real * scale, imag * scale], -1)


def _gan_enhance_segment(model, segment, norm_factor, device: str):
    """1 区間（10 秒以内）を強調する。ClearerVoice-Studio の推論と同じ手順。"""
    import torch

    input_len = segment.size(-1)
    frames = int(np.ceil(input_len / GAN_WIN_INC))
    padding = int(frames * GAN_WIN_INC) - input_len
    if padding > 0:
        segment = torch.cat([segment, segment[:, :padding]], dim=-1)
    segment = segment * norm_factor

    window = torch.hamming_window(GAN_WIN_LEN, periodic=True, device=segment.device)
    spec = torch.stft(segment, GAN_FFT_LEN, GAN_WIN_INC, GAN_WIN_LEN, window=window,
                      center=True, onesided=True, return_complex=True)
    spec = torch.view_as_real(spec).to(torch.float32)
    compressed = _power_compress(spec).permute(0, 1, 3, 2)

    real, imag = model(compressed)
    real, imag = real.permute(0, 1, 3, 2), imag.permute(0, 1, 3, 2)
    enhanced_spec = _power_uncompress(real, imag).squeeze(1)

    enhanced = torch.istft(torch.view_as_complex(enhanced_spec.contiguous()), GAN_FFT_LEN, GAN_WIN_INC,
                           GAN_WIN_LEN, window=window, center=True, onesided=True)
    enhanced = enhanced.squeeze(0) / norm_factor
    return enhanced[:input_len].detach().to("cpu").numpy()


def enhance_array_mossformergan(audio: np.ndarray, device: str) -> np.ndarray:
    """MossFormerGAN で 16kHz の音声を強調する（上限はまだ掛けていない）。

    10 秒を超える音声は 10 秒の窓・7.5 秒ずらしで区切り、つなぎ目の両端を捨てて並べる。
    """
    import torch

    model = _load_gan_model(device)
    inputs = torch.from_numpy(audio.astype(np.float32)[None, :]).to(device)
    total = inputs.size(-1)
    norm_factor = torch.sqrt(inputs.size(-1) / torch.sum(inputs ** 2.0, dim=-1).clamp_min(1e-12))

    window = int(DENOISE_SAMPLE_RATE * GAN_DECODE_WINDOW_S)
    if total <= window:
        with torch.no_grad():
            return _gan_enhance_segment(model, inputs, norm_factor, device)

    stride = int(window * 0.75)
    give_up = (window - stride) // 2
    outputs = np.zeros(total, dtype=np.float32)
    index = 0
    with torch.no_grad():
        while index + window <= total:
            piece = _gan_enhance_segment(model, inputs[:, index:index + window], norm_factor, device)
            if index == 0:
                outputs[index:index + window - give_up] = piece[:-give_up]
            else:
                outputs[index + give_up:index + window - give_up] = piece[give_up:-give_up]
            index += stride
        if index < total:
            piece = _gan_enhance_segment(model, inputs[:, index - give_up:], norm_factor, device)
            outputs[index:] = piece[give_up:]
    return outputs


def denoise_array_mossformergan(audio: np.ndarray, device: str, limit_db: float = LIMIT_DB) -> np.ndarray:
    """MossFormerGAN に上限を付けてノイズ除去する: y = 強調後 + 10^(−上限/20) × 元。"""
    enhanced = enhance_array_mossformergan(audio, device)
    enhanced = np.pad(enhanced, (0, max(0, len(audio) - len(enhanced))))[: len(audio)]
    mixed = enhanced + (10 ** (-limit_db / 20)) * audio
    peak = float(np.abs(mixed).max()) if len(mixed) else 0.0
    if peak > 0.999:
        mixed *= 0.999 / peak
    return mixed.astype(np.float32)


# ---------------------------------------------------------------- 公開の入り口

def denoise_array(audio: np.ndarray, sample_rate: int = DENOISE_SAMPLE_RATE, device: str = "auto",
                  method: str | None = None) -> np.ndarray:
    """1 次元の音声（16kHz）のノイズを除去する。method を指定しなければ計算機に合わせて選ぶ。"""
    chosen = method or select_method(device)
    if chosen not in METHODS:
        raise ValueError(f"知らないノイズ除去の方法です: {chosen}（{'・'.join(METHODS)}）")
    if chosen == "afftdn2":
        return denoise_array_afftdn2(audio, sample_rate)
    resolved = detect_device() if device in ("auto", "", None) else device
    return denoise_array_mossformergan(audio, resolved)


def _is_ready_for_denoise(source: Path) -> bool:
    """そのまま処理できる形（16kHz モノラルの wav）かどうか。"""
    if source.suffix.lower() != ".wav":
        return False
    try:
        info = sf.info(str(source))
    except Exception:
        return False
    return info.samplerate == DENOISE_SAMPLE_RATE and info.channels == 1


def denoise_wav(input_wav_path: str | Path, output_dir: str | Path | None = None, device: str = "auto",
                method: str | None = None, progress_callback: ProgressCallback | None = None) -> Path:
    """wav ファイルのノイズを除去する。出力は <作業フォルダ>/denoise_<手法>_<名前>.wav（16kHz モノラル）。"""
    source = Path(input_wav_path).expanduser().resolve()
    if source.suffix.lower() != ".wav":
        raise ValueError(f"入力ファイルは wav にしてください: {source}")
    return denoise_media(source, output_dir=output_dir, device=device, method=method,
                         progress_callback=progress_callback)


def denoise_media(input_path: str | Path, output_dir: str | Path | None = None, device: str = "auto",
                  method: str | None = None, progress_callback: ProgressCallback | None = None) -> Path:
    """音声・動画ファイルを 16kHz モノラル wav にしてから、ノイズを除去する。

    出力の名前は denoise_<手法>_<元の名前>.wav（手法は mfg: MossFormerGAN、af2: afftdn2）。
    """
    source = Path(input_path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"入力ファイルが見つかりません: {source}")

    chosen = method or select_method(device)
    if progress_callback:
        progress_callback(0.0, f"ノイズを取り除いています（{METHODS[chosen]}）")

    if _is_ready_for_denoise(source):
        # すでに 16kHz モノラルの wav なら、変換を挟まずそのまま読む（名前に _mono を重ねない）
        prepared = source
        target_dir = Path(output_dir).expanduser().resolve() if output_dir else source.parent
    else:
        prepared = convert_media_to_wavs(source, output_dir=output_dir, sample_rate=DENOISE_SAMPLE_RATE,
                                         split_channels=False).mixed_mono_wav
        target_dir = prepared.parent
    audio, sample_rate = sf.read(str(prepared), dtype="float32", always_2d=True)
    processed = denoise_array(audio[:, 0], sample_rate, device=device, method=chosen)

    target_dir.mkdir(parents=True, exist_ok=True)
    output_path = target_dir / f"{DENOISE_PREFIX}{METHOD_TAGS[chosen]}_{prepared.name}"
    sf.write(str(output_path), processed, sample_rate, subtype="PCM_16")
    if progress_callback:
        progress_callback(1.0, "ノイズを取り除きました")
    return output_path
