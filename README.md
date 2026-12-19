# とらのすけ

<img src="https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/asset/tranosuke.png" alt="とらのすけ" width="200">

研究用の日本語音声コーパス作成アプリです。  
メディア変換、回り込み除去、ノイズ除去、話者分離つきIPU書き起こし、形態素解析、音素・単語アラインメント、コーパス一括作成を、
手元で動くブラウザの画面とコマンドラインの両方から扱えます。

## はじめる

```bash
pip install tranosuke    # 窓で使うなら pip install "tranosuke[desktop]"
pip install "pydomino @ git+https://github.com/DwangoMediaVillage/pydomino"   # 音素アラインメント（PyPI にないので GitHub から）
tranosuke app            # ブラウザで画面を開く（http://127.0.0.1:8770）
tranosuke-app            # 窓（デスクトップアプリ）で開く
python app.py            # 取ってきたソースのまま動かすとき（ブラウザは開かず、URL を表示する）
```

GPU で使うときは、PyTorch を環境に合った版で入れてください（例: `pip install torch==2.9.0 torchaudio==2.9.0 --index-url https://download.pytorch.org/whl/cu126`）。

画面で会話の音声や動画を入れて「処理を始める」を押すと、書き起こし、形態素解析、音素・単語アラインメント、書き出しまでまとめて実行します。
左の一覧から、変換・回り込み除去・ノイズ除去・書き起こし・形態素解析・アラインメント・LUU 作成・書き出し・伏せ字を 1 つずつ行うこともできます。できあがった書き起こしは、同じ画面で音声を聞きながら直せます。画面は日本語と英語を切り替えられます。

```mermaid
flowchart LR
    A["音声・動画"] --> B["録音の準備"]
    B --> C["書き起こし"]
    C --> D["IPU.csv"]
    D --> E["形態素解析・アラインメント"]
    E --> F["単語・音素・モーラの CSV"]
    E --> G["ELAN・Praat"]
```

同じ処理をコマンドラインから実行する例です。

```bash
python -m tranosuke corpus sample/sample.wav --output-dir output
```

## 説明書

- [インストールと初回セットアップ](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/install.md)
- [画面の使い方、話者別マイク、書き起こしの修正](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/gui.md)
- [コマンドラインの例](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/cli.md)
- [Python API](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/api.md)
- [出力ファイルと CSV の列](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/output.md)
- [固有名詞や指定した区間を、文字と音声で伏せる](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/anonymize.md)
- [LUU（長い発話単位）の規則と、できること・できないこと](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/luu.md)
- [サンプル音声の中身と作り方](https://github.com/Taiga-Mori/tranosuke/blob/main/sample/README.md)

## 注意点

- 長い音声や話者数が多い音声は時間がかかります
- ノイズ除去は GPU・MPS があれば MossFormerGAN（上限 12dB）、CPU だけなら ffmpeg の afftdn2 を使います。書き起こしは良くならないので、既定ではかけません
- GPUを指定しても環境上使えない場合はCPUへフォールバックすることがあります
- 精度は音質、雑音、重なり発話に大きく左右されます
- Whisper は無音や雑音から「ご視聴ありがとうございました」などの定型文や、同じ語の繰り返しを出力することがあります。とらのすけではこれを判定・除外しません
- 書き起こしの正規化による読みは推測です。単位の読み方（`km` を「キロ」と言うか「キロメートル」と言うか）など、実際の発話と違うことがあります
- 中国語の漢字は日本語の漢字と区別できないため、日本語の読みで推測されます

## 謝辞

とらのすけは、以下のライブラリ、モデル、ツール、データ資源に支えられています。

- [DiariZen](https://github.com/BUTSpeechFIT/DiariZen) / [BUT-FIT/diarizen-wavlm-large-s80-md-v2](https://huggingface.co/BUT-FIT/diarizen-wavlm-large-s80-md-v2): 話者分離（コードを取り込んでいます。[THIRD_PARTY_NOTICES.md](https://github.com/Taiga-Mori/tranosuke/blob/main/THIRD_PARTY_NOTICES.md)）
- [pyannote.audio](https://github.com/pyannote/pyannote-audio): 話者分離のパイプライン
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): Whisper書き起こし
- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) / [Ruby-ASR-1.7B](https://huggingface.co/hshispeech/Ruby-ASR-1.7B): Ruby-ASR 書き起こし
- [pydomino](https://github.com/DwangoMediaVillage/pydomino): 音素アラインメント
- [MeCab](https://taku910.github.io/mecab/) / [mecab-python3](https://github.com/SamuraiT/mecab-python3): 形態素解析
- [UniDic-CSJ](https://clrd.ninjal.ac.jp/unidic/): 日本語形態素解析辞書
- [ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio) / [MossFormerGAN_SE_16K](https://huggingface.co/alibabasglab/MossFormerGAN_SE_16K): ノイズ除去（コードを取り込んでいます。[THIRD_PARTY_NOTICES.md](https://github.com/Taiga-Mori/tranosuke/blob/main/THIRD_PARTY_NOTICES.md)）
- [MaAI](https://github.com/MaAI-Kyoto/MaAI): 回り込み除去（コードを取り込んでいます。[THIRD_PARTY_NOTICES.md](https://github.com/Taiga-Mori/tranosuke/blob/main/THIRD_PARTY_NOTICES.md)）
- [Irodori-TTS](https://github.com/Aratako/Irodori-TTS): サンプル音声の合成（[sample/README.md](https://github.com/Taiga-Mori/tranosuke/blob/main/sample/README.md)）
- [FFmpeg](https://ffmpeg.org/): メディア変換と、CPU でのノイズ除去（afftdn2）
- [PyTorch](https://pytorch.org/) / [torchaudio](https://pytorch.org/audio/stable/index.html): 音声処理とGPU実行基盤
- [librosa](https://librosa.org/), [soundfile](https://python-soundfile.readthedocs.io/), [NumPy](https://numpy.org/), [pandas](https://pandas.pydata.org/): 音声・表形式データ処理

これらの開発・公開に関わるすべての方々に感謝します。

## ライセンス

とらのすけのソースコードは [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0) で公開しています（全文は [LICENSE.md](https://github.com/Taiga-Mori/tranosuke/blob/main/LICENSE.md)）。

- 非商用の目的であれば、使う・改変する・再配布する・改変したものを公開することができます。個人の研究や学習、大学・公的研究機関・非営利団体での利用は、資金の出どころにかかわらず認められます。
- 商用の目的で使うことはできません。
- 配布するときは、受け取る人にライセンスの全文（または上の URL）と、LICENSE.md の先頭にある `Required Notice:` の行を渡してください。

とらのすけが実行時に使うライブラリ・モデル・辞書は、それぞれのライセンスに従います（上の「謝辞」を参照）。たとえば、話者分離のモデル BUT-FIT/diarizen-wavlm-large-s80-md-v2 は CC BY-NC 4.0（非商用）、話者の声を比べるモデル pyannote/wespeaker-voxceleb-resnet34-LM は CC BY 4.0、Ruby-ASR-1.7B と Qwen3-ASR は Apache-2.0 です。論文などで使う場合は、各プロジェクトが求める文献も引用してください。
