"""MossFormerGAN（16kHz の音声強調）のモデル。

ClearerVoice-Studio（https://github.com/modelscope/ClearerVoice-Studio、Apache License 2.0）から
推論に要る部分だけを取り込んだもの。重み（last_best_checkpoint.pt）は Hugging Face の
alibabasglab/MossFormerGAN_SE_16K（Apache-2.0）から自動で落とす。
"""
from .generator import MossFormerGAN_SE_16K  # noqa: F401
