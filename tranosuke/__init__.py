import os
import warnings

__version__ = "0.1.1"

# MPS 未対応の演算があっても落ちずに CPU で計算させる（torch を import する前に設定が必要）
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

# 音声は soundfile で読み、pyannote にはメモリ上の波形を渡すので torchcodec は使わない。
# FFmpeg の共有ライブラリが無い環境で pyannote が import 時に出す警告は、結果に関係しないので出さない
warnings.filterwarnings("ignore", message=r"\s*torchcodec is not installed correctly", category=UserWarning)

from tranosuke.alignment import align_phonemes_and_words
from tranosuke.bleed import remove_bleed
from tranosuke.config import (
    AppPaths,
    ensure_ffmpeg_runtime,
    ensure_mossformergan_weights,
    get_app_paths,
    initialize_app,
    read_user_config,
    save_huggingface_token,
)
from tranosuke.corpus import build_corpus
from tranosuke.denoise import denoise_media, denoise_wav, select_method
from tranosuke.editing import load_ipus, redo_analysis, save_ipus
from tranosuke.export import export_annotations
from tranosuke.luu import build_luus, build_luus_from_word_csv
from tranosuke.media import convert_media_to_wavs
from tranosuke.morphology import analyze_ipu_csv, analyze_ipus
from tranosuke.transcription import transcribe_ipus, transcribe_media_to_ipu_csv

__all__ = [
    "AppPaths",
    "align_phonemes_and_words",
    "analyze_ipu_csv",
    "analyze_ipus",
    "build_corpus",
    "build_luus",
    "build_luus_from_word_csv",
    "convert_media_to_wavs",
    "denoise_media",
    "denoise_wav",
    "ensure_ffmpeg_runtime",
    "export_annotations",
    "ensure_mossformergan_weights",
    "get_app_paths",
    "initialize_app",
    "load_ipus",
    "read_user_config",
    "redo_analysis",
    "remove_bleed",
    "save_huggingface_token",
    "save_ipus",
    "select_method",
    "transcribe_ipus",
    "transcribe_media_to_ipu_csv",
]
