# 文字と音声を伏せる

[README に戻る](../README.md)

コーパス作成の出力フォルダを使います。辞書で固有名詞と判定した語が候補に出ます。

```bash
python -m tranosuke anonymize output_dir
python -m tranosuke anonymize output_dir --all-words
python -m tranosuke anonymize output_dir --select 001234A:3
```

一覧の列は語の ID、音声区間（秒）、表層形です。対象を複数選ぶ場合は ID を空白で区切ります。選択した語を `■` に置き換えた `IPU.csv` と、その時刻の音声をピー音に置き換えた WAV が `output_dir/anonymized/` に入ります。

`word.csv` と `word2IPU.csv` に対応するアラインメントがあれば語の時刻を使います。対応が取れない語では発話区間全体にピー音が付きます。複数マイクの録音は、回り込みにも対応するため、全マイクで同じ区間を置き換えます。元のフォルダと伏せ字を付けたフォルダは分けて扱い、公開前には、候補に出なかった名前や内容も含めて確認してください。
