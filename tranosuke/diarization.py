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
    return pipeline({"waveform": waveform, "sample_rate": sample_rate}, hook=hook, **bounds)
