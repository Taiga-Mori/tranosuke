# 第三者のコードのライセンス

とらのすけには、ほかのプロジェクトのコードを取り込んだ部分があります。取り込んだコードは、元のライセンスに従います。

## MaAI（マイクの回り込みの除去）

- 取り込んだ場所: `tranosuke/third_party/maai_bleed/`
- 元: https://github.com/MaAI-Kyoto/MaAI の `src/maai/bleed/`（`_bands.py` と `offline/`）。commit ec88ff4 の版に、話者3人以上に対応させる変更と、オフラインのウォームスタート（フィルタを先頭 60 秒で学習してから、学習し終えた状態で先頭から処理し直す）を加えたもの（とらのすけの作者による）。
- 論文などで使う場合は、MaAI の README にある文献の引用もお願いします。

```text
MIT License

Copyright (c) 2025 MaAI Development Team

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## ClearerVoice-Studio（ノイズ除去の MossFormerGAN）

- 取り込んだ場所: `tranosuke/third_party/mossformer_gan_se/`
- 元: https://github.com/modelscope/ClearerVoice-Studio の `clearvoice/models/mossformer_gan_se/`（`generator.py`・`conv_module.py`・
  `mossformer.py`・`se_layer.py`・`fsmn.py`・`conformer.py`・`get_layer_from_string.py`）。
  推論にしか使わないので、識別器（`discriminator.py`）の読み込みと学習用の分岐を外している（とらのすけの作者による）。
  音声を強調する手順（10 秒窓での区切り、振幅の 0.3 乗の圧縮、STFT の設定）は `tranosuke/denoise.py` に書き直してあり、
  計算は公式の `clearvoice/utils/decode.py` と同じ（複素数を使わない書き方にして、Apple の MPS でも動くようにした）。
- モデルの重み（Hugging Face の `alibabasglab/MossFormerGAN_SE_16K`）も Apache-2.0 です。

```text
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.

   （全文: https://www.apache.org/licenses/LICENSE-2.0 ）
```

## DiariZen（話者分離）

- 取り込んだ場所: `tranosuke/third_party/diarizen/`
- 元: https://github.com/BUTSpeechFIT/DiariZen の `diarizen/models/`（`eend/model_wavlm_conformer.py`、`module/`）。commit 844f555 の版。
  素の pyannote.audio 4.x で動くように、土台のクラス（`base.py`）と受容野の関数の呼び方だけを変えている。
- モデルの重み（BUT-FIT/diarizen-wavlm-large-s80-md-v2）は CC BY-NC 4.0（非商用）で、コードとは別のライセンスです。
- 論文などで使う場合は、DiariZen の README にある文献の引用もお願いします。

```text
MIT License

Copyright (c) 2024 BUT Speech@FIT

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
