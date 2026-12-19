"""話者分離（誰がいつ話したかを調べる）。

DiariZen（WavLM ＋ Conformer、BUT Speech@FIT、MIT）のモデルを、pyannote.audio のパイプラインで動かす。
モデルは Hugging Face から自動で取得する（アクセストークンも利用条件への同意も要らない）。
千葉3人会話コーパスでの DER は 15.3（collar 0.25）で、以前使っていた pyannote の既定のモデル（30.8）より良い。
"""

import os
from pathlib import Path

import toml
import torch
from scipy.ndimage import median_filter

from tranosuke.third_party.diarizen.model_wavlm_conformer import Model as DiariZenModel

# 話者分離のモデル（重みは CC BY-NC 4.0。非商用）と、話者の声を比べるためのモデル（CC BY 4.0）
DIARIZATION_REPO = "BUT-FIT/diarizen-wavlm-large-s80-md-v2"
EMBEDDING_REPO = "pyannote/wespeaker-voxceleb-resnet34-LM"
EMBEDDING_FILE = "pytorch_model.bin"
# 区間の推定をならす幅（フレーム数）。DiariZen の設定どおり
MEDIAN_FILTER_FRAMES = 11
# MPS（Apple GPU）でまとめて計算する区切りの数。DiariZen の設定（32）のままだと作業用のメモリが
# 16〜21GB に膨らみ、24GB の M3 ではスワップに追い出されて 5 分の音声に 16 分かかった。
# 8 なら 8GB・1 分 24 秒、4 なら 5GB・1 分 53 秒。GPU に使える目安が小さい Mac（16GB 以下）では 4 にする
MPS_BATCH_SIZE = 8
MPS_SMALL_BATCH_SIZE = 4
MPS_SMALL_MEMORY_BYTES = 18 * 1000**3


def _mps_batch_size() -> int:
    try:
        recommended = torch.mps.recommended_max_memory()
    except Exception:
        return MPS_SMALL_BATCH_SIZE
    return MPS_BATCH_SIZE if recommended >= MPS_SMALL_MEMORY_BYTES else MPS_SMALL_BATCH_SIZE


def _allow_torch_checkpoint_globals() -> None:
    """torch 2.6 以降は既定で重みしか読まない。pyannote 公式の重みに入っている型だけを許可する。"""
    from pyannote.audio.core.task import Problem, Resolution, Specifications

    if hasattr(torch.serialization, "add_safe_globals"):
        torch.serialization.add_safe_globals(
            [torch.torch_version.TorchVersion, Problem, Resolution, Specifications]
        )


def _pipeline_class():
    from pyannote.audio.pipelines import SpeakerDiarization

    class DiariZenPipeline(SpeakerDiarization):
        """pyannote のパイプラインに、DiariZen の中央値フィルタを足したもの。"""

        def get_segmentations(self, file, hook=None):
            segmentations = super().get_segmentations(file, hook=hook)
            segmentations.data = median_filter(
                segmentations.data, size=(1, MEDIAN_FILTER_FRAMES, 1), mode="reflect"
            )
            return segmentations

    return DiariZenPipeline


def load_diarization_pipeline(device: str = "cpu", device_index: int | None = None):
    """話者分離のパイプラインを読み込む（初回だけモデルを約 300MB ダウンロードする）。"""
    from huggingface_hub import hf_hub_download, snapshot_download

    _allow_torch_checkpoint_globals()
    hub = Path(snapshot_download(DIARIZATION_REPO))
    config = toml.load(hub / "config.toml")
    model = DiariZenModel(**config["model"]["args"])
    checkpoint = torch.load(hub / "pytorch_model.bin", map_location="cpu", weights_only=False)
    model.load_state_dict(checkpoint.get("state_dict", checkpoint))
    model.eval()

    inference, clustering = config["inference"]["args"], config["clustering"]["args"]
    pipeline = _pipeline_class()(
        segmentation=model,
        segmentation_step=inference["segmentation_step"],
        embedding=hf_hub_download(EMBEDDING_REPO, EMBEDDING_FILE),
        embedding_exclude_overlap=True,
        plda=str(hub / "plda"),
        clustering=clustering["method"],
        embedding_batch_size=inference["batch_size"],
        segmentation_batch_size=inference["batch_size"],
    )
    pipeline.instantiate(
        {
            "clustering": {
                "threshold": clustering["ahc_threshold"],
                "Fa": clustering["Fa"],
                "Fb": clustering["Fb"],
            }
        }
    )
    pipeline.min_speakers = clustering["min_speakers"]
    pipeline.max_speakers = clustering["max_speakers"]

    if device == "cuda":
        pipeline.to(torch.device(f"cuda:{device_index or 0}"))
    elif device == "mps":
        pipeline.to(torch.device("mps"))
        batch_size = min(inference["batch_size"], _mps_batch_size())
        pipeline.segmentation_batch_size = batch_size
        pipeline.embedding_batch_size = batch_size
    return pipeline


def diarize(pipeline, waveform, sample_rate: int, num_speakers: int | None = None, hook=None):
    """話者分離を実行する。num_speakers がわかっていれば渡すと精度が上がる。"""
    bounds = (
        {"num_speakers": num_speakers}
        if num_speakers
        else {
            "min_speakers": getattr(pipeline, "min_speakers", 1),
            "max_speakers": getattr(pipeline, "max_speakers", 20),
        }
    )
    while True:
        try:
            result = pipeline({"waveform": waveform, "sample_rate": sample_rate}, hook=hook, **bounds)
            break
        except (MemoryError, getattr(torch, "OutOfMemoryError", MemoryError)):
            # GPU のメモリが足りない（4GB の GPU では DiariZen の 32 ずつが載らない）。まとめる数を半分にして
            # やり直す。小さくした数は pipeline に残るので、次の話者からは初めから小さい数で動く
            if not _halve_batch_size(pipeline):
                raise
    _release_gpu_memory(pipeline)
    return result


def _halve_batch_size(pipeline) -> bool:
    """まとめて計算する区切りの数を半分にする。もう 1 なら False。"""
    size = min(pipeline.segmentation_batch_size, pipeline.embedding_batch_size)
    if size <= 1:
        return False
    pipeline.segmentation_batch_size = pipeline.embedding_batch_size = size // 2
    _release_gpu_memory(pipeline)
    return True


def _release_gpu_memory(pipeline) -> None:
    # 使い終わった作業用メモリは手元に残るので、書き起こしや次の話者の前に返す
    device = str(getattr(pipeline, "device", ""))
    if device.startswith("mps"):
        torch.mps.empty_cache()
    elif device.startswith("cuda"):
        torch.cuda.empty_cache()
