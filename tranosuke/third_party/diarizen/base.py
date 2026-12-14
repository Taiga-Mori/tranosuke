"""DiariZen のモデルを、素の pyannote.audio 4.x の上で動かすための土台。

DiariZen は pyannote.audio 3.1.1 を改造したものを同梱していて、その改造のうちモデル側で要るのは
「学習用の Task を使わずに、設定の値から仕様（Specifications）を決める」ことだけ。ここではそれだけを行う。
"""

from pyannote.audio.core.model import Model
from pyannote.audio.core.task import Problem, Resolution, Specifications
from pyannote.audio.utils.powerset import Powerset


class DiariZenBaseModel(Model):
    def __init__(
        self,
        sample_rate: int = 16000,
        num_channels: int = 1,
        task=None,
        max_speakers_per_chunk: int = 4,
        max_speakers_per_frame: int = 2,
        duration: int = 5,
        min_duration: int = 5,
        warm_up: float = 0.0,
        mono: str = "downmix",
    ):
        # pyannote 4.x はモノラルだけを扱う。DiariZen の 1 チャンネル版も、使うのは selected_channel の 1 本だけ
        super().__init__(sample_rate=sample_rate, num_channels=1, task=task)
        self.sample_rate = sample_rate
        self.specifications = Specifications(
            problem=Problem.MULTI_LABEL_CLASSIFICATION
            if max_speakers_per_frame is None
            else Problem.MONO_LABEL_CLASSIFICATION,
            resolution=Resolution.FRAME,
            duration=duration,
            min_duration=min_duration,
            warm_up=warm_up,
            classes=[f"speaker#{i + 1}" for i in range(max_speakers_per_chunk)],
            powerset_max_classes=max_speakers_per_frame,
            permutation_invariant=True,
        )
        if self.specifications.powerset:
            self.powerset = Powerset(
                len(self.specifications.classes), self.specifications.powerset_max_classes
            )
