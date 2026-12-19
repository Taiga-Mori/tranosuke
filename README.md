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

## 使い方

写真は、リポジトリの [sample/](https://github.com/Taiga-Mori/tranosuke/tree/main/sample) にある 3 人の会話（1 人 1 本のピンマイク）でコーパスを作ったときの画面です。

### 1. 処理を選んで、録音を入れる

![ステップ 1: 左で「コーパスを作る」を選び、話者ごとのマイクの音声を入れる](https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/docs/media/tranosuke-step1-ja.png)

左の一覧で、する処理を選びます。書き起こしから書き出しまでまとめて行うなら「コーパスを作る」です。会話の音声や動画は「ファイルを選ぶ」「一覧から選ぶ」か、パスを書いて入れます。1 人 1 本のマイクで録ったときは全員分を入れると、入れた順に話者 A・B・C… になり、ほかの人の声の回り込みを取り除いてから書き起こします。全員を 1 本で録ったときは、話者分離で話者を分けます。設定で書き起こしのモデル、話者の人数、話題や人名などの文脈、書き出す形式、出力先を決めて「処理を始める」を押します。

### 2. 処理が終わるのを待つ

![ステップ 2: 処理中は、いまの段階と経過時間が出る](https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/docs/media/tranosuke-step2-ja.png)

処理中は、いまの段階、進み具合、経過時間が下に出ます。処理は 1 件ずつで、終わるまで次の処理は始められません。「中止」でいつでも止められます。サンプルの 1 分ほどの会話は、Apple M シリーズの Mac で 2〜3 分で終わります（初回はモデルのダウンロードが加わります）。

### 3. できたものを確かめる

![ステップ 3: 終わると、できたファイルの一覧と次の操作が出る](https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/docs/media/tranosuke-step3-ja.png)

出力先の「録音の名前」のフォルダに、発話（IPU）・形態素・単語・音素・モーラの CSV と、設定で選んだ形式（ELAN の .eaf、Praat の .TextGrid など）のファイルができます。列の意味は[出力ファイルと CSV の列](https://github.com/Taiga-Mori/tranosuke/blob/main/docs/output.md)にまとめています。「結果のフォルダを開く」で開き、「書き起こしを直す」でそのまま次の画面に進めます。

### 4. 書き起こしを聞きながら直す

![ステップ 4: 怪しい順に並べ、選んだ発話の音声と前後の発話を見ながら直す](https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/docs/media/tranosuke-step4-ja.png)

書き起こしを表で直します。「怪しい順」にすると、書き起こしのときの生成トークン確率が低い発話から並びます。発話を選ぶと、その発話の音声、前後 5 秒を含む全話者の音声、前後の発話が右に出て、確率の低い文字には色が付きます。話者・時刻・文字を直したら「保存してやり直す」で、形態素解析・アラインメント・書き出しまで作り直します。

### 5. 公開する前に伏せ字にする

![ステップ 5: マイクごとに聞いて伏せる区間を決め、伏せる語を選ぶ](https://raw.githubusercontent.com/Taiga-Mori/tranosuke/main/docs/media/tranosuke-step5-ja.png)

「伏せ字にする」では、マイクごとの音声を聞きながら「始まり」「終わり」で区間を決めると、その時間がピー音になります。ほかの人のマイクに声が回り込んでいることがあるので、区間ごとにピー音を入れるマイクを選べます。固有名詞などの候補の語を選ぶと、書き起こしを ■ にし、全部の音声でその語の時間をピー音にします。元のファイルは変えず、作業用フォルダの `anonymized/` にコピーを作ります。公開する前には、候補に出なかった名前や内容も確かめてください。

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

とらのすけのソースコードは [GNU Affero General Public License v3.0 or later](https://github.com/Taiga-Mori/tranosuke/blob/main/LICENSE)（AGPL-3.0-or-later）で公開しています（EAGLE・CAMO・PANDA と同じです）。
ライセンスの条件に従えば、商用・非商用を問わず使う・改変する・再配布することができます。改変したものを配布したり、ネットワーク越しに使わせたりするときは、そのソースコードも同じライセンスで公開してください。
取り込んだほかのプロジェクトのコード（MIT・Apache-2.0）は、元のライセンスに従います（[THIRD_PARTY_NOTICES.md](https://github.com/Taiga-Mori/tranosuke/blob/main/THIRD_PARTY_NOTICES.md)）。

とらのすけはモデルの重みを同梱せず、初めて使うときにそれぞれの配布元から落とします。モデル・辞書は、それぞれのライセンスに従います。とらのすけを商用で使えても、モデルを商用で使う権利が付くわけではありません。

| モデル・辞書 | 使うところ | ライセンス |
| --- | --- | --- |
| [BUT-FIT/diarizen-wavlm-large-s80-md-v2](https://huggingface.co/BUT-FIT/diarizen-wavlm-large-s80-md-v2) | 全員を 1 本で録った音声の話者分離 | CC BY-NC 4.0（**非商用**） |
| [pyannote/wespeaker-voxceleb-resnet34-LM](https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM) | 話者分離で声を比べる | CC BY 4.0 |
| [Ruby-ASR-1.7B](https://huggingface.co/hshispeech/Ruby-ASR-1.7B)・Qwen3-ASR | 書き起こし | Apache-2.0 |
| Whisper（faster-whisper） | 書き起こし | MIT |
| [MossFormerGAN_SE_16K](https://huggingface.co/alibabasglab/MossFormerGAN_SE_16K) | ノイズ除去 | Apache-2.0 |
| pydomino の音素モデル | 音素アラインメント | MIT |
| [UniDic-CSJ](https://clrd.ninjal.ac.jp/unidic/) | 形態素解析 | GPL / LGPL / BSD から選択 |

**全員を 1 本の音声で録った会話の話者分離には、非商用のモデルを使います。** 商用の目的では、話者ごとのマイクで録った音声を使うか、自分で用意した話者分離を使ってください。
論文などで使う場合は、各プロジェクトが求める文献も引用してください。
