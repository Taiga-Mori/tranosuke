import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from tranosuke.utils import download_and_extract, download_file


UNIDIC_CSJ_URL = "https://clrd.ninjal.ac.jp/unidic_archive/2302/unidic-csj-202302.zip"
PYDOMINO_MODEL_URL = (
    "https://github.com/DwangoMediaVillage/pydomino/raw/main/onnx_model/phoneme_transition_model.onnx"
)
# ノイズ除去に使う MossFormerGAN の重み（Apache-2.0。ClearerVoice-Studio の公式の重み）
MOSSFORMERGAN_REPO = "alibabasglab/MossFormerGAN_SE_16K"
MOSSFORMERGAN_FILE = "last_best_checkpoint.pt"
# ffmpeg の版は 9.1 に固定する（「最新」にすると、版によって afftdn の効き方と遅れが変わり、
# ノイズ除去の結果が黙って変わってしまうため。2026-12-15 に決定）。
FFMPEG_VERSION = "9.1"
# (system, arm) -> 静的ビルドの ffmpeg 配布URL。macOS/Linux は martin-riedl.de、Windows は gyan.dev。
FFMPEG_DOWNLOAD_URLS = {
    ("Darwin", True): "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/ffmpeg.zip",
    ("Darwin", False): "https://ffmpeg.martin-riedl.de/download/macos/amd64/1795212433_9.1/ffmpeg.zip",
    ("Linux", True): "https://ffmpeg.martin-riedl.de/download/linux/arm64/1795204341_9.1/ffmpeg.zip",
    ("Linux", False): "https://ffmpeg.martin-riedl.de/download/linux/amd64/1795205506_9.1/ffmpeg.zip",
    ("Windows", False): "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip",
    # Windows on ARM は x64 エミュレーションで動く
    ("Windows", True): "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip",
}


@dataclass(frozen=True)
class AppPaths:
    base_dir: Path
    cache_dir: Path
    runtime_dir: Path
    models_dir: Path
    tools_dir: Path
    config_path: Path
    unidic_dir: Path
    phoneme_model_path: Path
    ffmpeg_dir: Path
    ffmpeg_binary_path: Path
    system: str
    machine: str
    device: str


def detect_device() -> str:
    """Return the best available Torch device without importing Torch at module load time."""
    try:
        import torch
    except ModuleNotFoundError:
        return "cpu"

    try:
        if torch.cuda.is_available():
            torch.empty(1, device="cuda")
            return "cuda"
    except Exception:
        pass

    try:
        if torch.backends.mps.is_available():
            torch.empty(1, device="mps")
            return "mps"
    except Exception:
        pass

    return "cpu"


def is_mps_available() -> bool:
    try:
        import torch

        return torch.backends.mps.is_available()
    except Exception:
        return False


def list_cuda_devices() -> list[dict[str, int | str | None]]:
    try:
        import torch
    except ModuleNotFoundError:
        return []

    try:
        if not torch.cuda.is_available():
            return []

        devices = []
        for index in range(torch.cuda.device_count()):
            props = torch.cuda.get_device_properties(index)
            free_memory, total_memory = torch.cuda.mem_get_info(index)
            devices.append(
                {
                    "index": index,
                    "name": props.name,
                    "free_gb": round(free_memory / 1024**3, 1),
                    "total_gb": round(total_memory / 1024**3, 1),
                }
            )
        return devices
    except Exception:
        return []


def get_base_dir() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    """辞書・モデル・処理の記録・設定を置くフォルダ（PANDA・CAMO と同じ決め方）。

    TRANOSUKE_HOME があればそこ。前の版の ~/.tranosuke があれば、落とした辞書やモデルを使い続けるために
    そこ。どちらもなければ OS ごとの場所（macOS: ~/Library/Application Support/Tranosuke、
    Windows: %LOCALAPPDATA%\\Tranosuke、Linux: ~/.local/share/tranosuke）。
    """
    if os.environ.get("TRANOSUKE_HOME"):
        return Path(os.environ["TRANOSUKE_HOME"]).expanduser().resolve()
    legacy = Path.home() / ".tranosuke"
    if legacy.is_dir():
        return legacy
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Tranosuke"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Tranosuke"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tranosuke"


def get_app_paths() -> AppPaths:
    base_dir = get_base_dir()
    cache_dir = default_data_dir()
    runtime_dir = cache_dir / "runtime"
    models_dir = cache_dir / "models"
    tools_dir = runtime_dir / "tools"
    system = platform.system()
    machine = platform.machine().lower()

    ffmpeg_binary = "ffmpeg.exe" if system == "Windows" else "ffmpeg"
    return AppPaths(
        base_dir=base_dir,
        cache_dir=cache_dir,
        runtime_dir=runtime_dir,
        models_dir=models_dir,
        tools_dir=tools_dir,
        config_path=cache_dir / "config.yaml",
        unidic_dir=models_dir / "unidic-csj-202302",
        phoneme_model_path=models_dir / "phoneme_transition_model.onnx",
        ffmpeg_dir=tools_dir / "ffmpeg",
        ffmpeg_binary_path=tools_dir / "ffmpeg" / ffmpeg_binary,
        system=system,
        machine=machine,
        device=detect_device(),
    )


def _ensure_directories(paths: AppPaths) -> None:
    for directory in [paths.cache_dir, paths.runtime_dir, paths.models_dir, paths.tools_dir]:
        directory.mkdir(parents=True, exist_ok=True)


def _ensure_config_file(paths: AppPaths) -> None:
    if paths.config_path.exists():
        return
    with open(paths.config_path, "w", encoding="utf-8") as file:
        yaml.safe_dump({}, file, allow_unicode=True, sort_keys=False)


def _ensure_unidic(paths: AppPaths) -> None:
    download_and_extract(UNIDIC_CSJ_URL, paths.unidic_dir)


def _ensure_phoneme_model(paths: AppPaths) -> None:
    download_file(PYDOMINO_MODEL_URL, paths.phoneme_model_path)


def ensure_mossformergan_weights() -> Path:
    """ノイズ除去（MossFormerGAN）の重みを用意する。初めて使うときに Hugging Face から落とす。"""
    from huggingface_hub import hf_hub_download

    paths = get_app_paths()
    _ensure_directories(paths)
    target = paths.models_dir / "MossFormerGAN_SE_16K" / MOSSFORMERGAN_FILE
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    downloaded = hf_hub_download(MOSSFORMERGAN_REPO, MOSSFORMERGAN_FILE)
    shutil.copy2(downloaded, target)
    return target


def is_runnable(executable: str | Path) -> bool:
    """Check that a binary actually runs here (e.g. an x86_64 build fails on Apple Silicon without Rosetta)."""
    try:
        subprocess.run([str(executable), "-version"], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def ensure_ffmpeg_runtime() -> Path:
    """Download a static ffmpeg build for this OS/CPU into ~/.tranosuke (once, on first launch)."""
    paths = get_app_paths()
    _ensure_directories(paths)

    if paths.ffmpeg_binary_path.exists() and is_runnable(paths.ffmpeg_binary_path):
        return paths.ffmpeg_binary_path

    is_arm = paths.machine in {"arm64", "aarch64"}
    url = FFMPEG_DOWNLOAD_URLS.get((paths.system, is_arm))
    if url is None:
        raise RuntimeError(f"この環境向けの ffmpeg を自動取得できません: {paths.system} / {paths.machine}")

    # 壊れた・別アーキテクチャの残骸があれば取り直す
    shutil.rmtree(paths.ffmpeg_dir, ignore_errors=True)
    extract_dir = paths.tools_dir / "ffmpeg_download"
    shutil.rmtree(extract_dir, ignore_errors=True)
    try:
        download_and_extract(url, extract_dir)
        binary_name = paths.ffmpeg_binary_path.name
        candidates = sorted(
            (path for path in extract_dir.rglob(binary_name) if path.is_file()),
            key=lambda path: len(path.parts),
        )
        if not candidates:
            raise FileNotFoundError(f"ダウンロードした ffmpeg が見つかりません: {extract_dir}")
        paths.ffmpeg_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidates[0], paths.ffmpeg_binary_path)
    finally:
        shutil.rmtree(extract_dir, ignore_errors=True)

    paths.ffmpeg_binary_path.chmod(0o755)
    if not is_runnable(paths.ffmpeg_binary_path):
        raise RuntimeError(f"ダウンロードした ffmpeg を実行できません: {paths.ffmpeg_binary_path}")
    return paths.ffmpeg_binary_path


def initialize_app(include_denoise: bool = False) -> AppPaths:
    """Prepare user config and officially downloadable runtime assets.

    include_denoise は、GPU・MPS があるときだけ意味がある（MossFormerGAN の重みを先に落としておく）。
    CPU のノイズ除去（afftdn2）は ffmpeg だけで動くので、何も要らない。
    """
    paths = get_app_paths()
    _ensure_directories(paths)
    _ensure_config_file(paths)
    _ensure_unidic(paths)
    _ensure_phoneme_model(paths)
    ensure_ffmpeg_runtime()

    if include_denoise and paths.device != "cpu":
        ensure_mossformergan_weights()

    return paths


def read_user_config() -> dict:
    paths = get_app_paths()
    if not paths.config_path.exists():
        return {}
    with open(paths.config_path, "r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def write_user_config(config: dict) -> None:
    paths = get_app_paths()
    _ensure_directories(paths)
    with open(paths.config_path, "w", encoding="utf-8") as file:
        yaml.safe_dump(config, file, allow_unicode=True, sort_keys=False)


def save_huggingface_token(token: str) -> None:
    config = read_user_config()
    config["HUGGINGFACE_ACCESS_TOKEN"] = token
    write_user_config(config)
