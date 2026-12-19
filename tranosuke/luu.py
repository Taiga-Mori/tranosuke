"""長い発話単位（LUU）を、語の品詞・活用形と、ポーズ・話者交替から規則で作る。

認定規則は『発話単位ラベリングマニュアル version 2.1』（Japanese Discourse Research Initiative, 2017）の
「長い発話単位」に従う。マニュアルは語の境界ごとに X → F → R → L の順に規則を当てはめる。
ここでは、そのうち書き起こしの形態素とポーズ・話者交替から決められるものだけを規則にしている。
どの規則で区切ったかは boundaryType に残す。

  boundaryType       マニュアルの規則
  INTERJECTION       R 境界: 応答系・感情表出系・呼びかけ系感動詞（付録 A）の後。続けて出る感動詞は 1 単位
  SENTENCE_END       L 統語的境界: 明示的な文末表現（述語〔＋助動詞〕〔＋終助詞〕）の後
  STRONG_CLAUSE      L 統語的境界: 独立度の高い従属節（が・けど・し〔＋終助詞〕）の後
  WEAK_CLAUSE        L 統語的境界: 独立度の低い従属節（から・ので・たら・て など）の後で、
                     同じ話者の感動詞・接続詞が続くか、あいづちでない話者交替が起きたとき
  RESPONSE           L 統語的境界: 語彙的なあいづち表現（そうそう・そうか・なるほど など）の後
  TURN               IPU の後で、あいづちでない話者交替が起きたとき。マニュアルでは、体言止めなどの
                     非明示的な文末（L）や言い止め（F）にあたる
  ADDITION           L 相互行為的境界: 述語末への付け足し（ポーズの後に助動詞・終助詞が続く）の前
  TOPIC              L 談話的境界: 話題導入表現（〜のは・〜ことは）の後に、ポーズが続くとき
  END                話者の最後の語

形態素とポーズだけでは決められないもの（このモジュールでは区切らない）:
  - X 境界（笑いなど）と F 境界（言いさし・言い止め）。書き起こしに非言語音や語断片の印がないため。
    ただし話者交替の前の言い止めは TURN で区切る。
  - 話者交替を伴わない、非明示的な文末表現（体言止め・「名詞＋ね」など）。
  - 引用節・連体節・挿入・言い直しの中に現れる文末表現の扱い（次に名詞・引用の助詞が続く場合を除く）。
  - 倒置要素の前後、文脈上の切れ目、まとめ表現の前、発話途中の働き掛け、応答の完結可能点。
"""
from pathlib import Path
import re

import pandas as pd

from tranosuke.utils import float_to_timecode, timecode_integer_digits

# 付録 A 応答系・感情表出系・呼びかけ系感動詞（長音・促音を除いた形で照合する）
RESPONSE_INTERJECTIONS = {
    "ああ", "あー", "あーん", "あい", "あっ", "あ", "あら", "いや", "うーん", "うん", "うお", "うむ", "うわ",
    "ええ", "えー", "えっ", "え", "おい", "おーい", "おお", "おー", "おっ", "お", "ね", "ねえ", "はあ", "はー",
    "はい", "ふう", "ふー", "ふむ", "ふむふむ", "ふん", "ふーん", "ふんふん", "へい", "へー", "へえ", "ほい",
    "ほう", "ほー", "ほほう", "ほほー", "まあ", "まー", "むむ", "もう", "もー", "もしもし", "やあ", "わあ", "わー",
    "わあい", "わーい", "わあん", "わーん",
}
# 付録 B 接続詞（相当表現）のうち、1 語の形で始まるもの。品詞が接続詞の語もすべて接続詞とみなす
CONJUNCTIONS = {
    "あと", "あるいは", "一方", "が", "けど", "けれど", "けれども", "けども", "さて", "さらに", "しかし", "しかも",
    "したがって", "じゃ", "じゃあ", "すなわち", "すると", "そこで", "そして", "それか", "それから", "そいから",
    "それじゃ", "そいじゃ", "そんじゃ", "それで", "そいで", "そんで", "それと", "それとも", "だが", "ですが",
    "だから", "ですから", "だけど", "だけれど", "だけども", "ですけど", "ですけれど", "ただ", "ただし", "だったら",
    "でしたら", "だって", "ちなみに", "つまり", "で", "では", "でも", "んで", "であれば", "とくに", "特に",
    "ところが", "ところで", "なお", "なおかつ", "ほいから", "ほいじゃ", "ほんじゃ", "ほいで", "ほんで", "まず",
    "また", "または", "もしくは", "もっとも", "ゆえに", "ようするに", "要するに", "よって",
}
# 語彙的なあいづち表現（表 4）。語をつなげた形で照合する
LEXICAL_RESPONSES = {"そう", "そうそう", "そうそうそう", "そうか", "そっか", "なるほど", "まあね"}
STRONG_CONJUNCTIVE = {"が", "けど", "けれど", "けども", "けれども", "し"}
# 表 3 独立度の低い従属節の末尾。接続助詞（て・で・から・ので・たら・ながら など）のほか、これらの語で終わるもの
WEAK_CLAUSE_ENDINGS = {"とか", "みたい", "よう", "いう", "言う"}
WEAK_CONJUNCTIVE = {"から", "ので", "んで", "たら", "だら", "て", "で", "ながら", "ば", "と", "のに", "ても", "でも"}
FINAL_FORMS = ("終止形", "命令形", "意志推量形")
NON_FINAL_FORMS = ("連用形", "未然形", "仮定形", "語幹")
PREDICATE_POS = {"動詞", "形容詞", "助動詞"}
# 文末表現の後でも、引用節・連体節として続くことを示す次の語
QUOTE_MARKERS = {"と", "って", "っていう", "とか", "みたい", "みたいな", "なんて"}
TOPIC_MARKERS = ("のは", "ことは", "のも")
BACKCHANNEL_MAX_WORDS = 6  # この語数以下で、感動詞・語彙的なあいづちだけの IPU をあいづちとみなす
TURN_OVERLAP = 0.3  # 秒。相手がこの時間だけ早く（重なって）話し始めても、話者交替とみなす

LUU_COLUMNS = ["filename", "speaker", "tier", "luuID", "startTime", "endTime", "luu", "luuType", "boundaryType",
               "IPUCount", "wordCount"]
WORD2LUU_COLUMNS = ["filename", "speaker", "wordID", "IPUID", "luuID", "startTime", "endTime", "orth", "nth", "len"]


def _text(value) -> str:
    return str(value).strip() if pd.notna(value) else ""


def _plain(text: str) -> str:
    """照合用に、カタカナをひらがなにし、長音・促音・引き伸ばしを除く。"""
    text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)
    return re.sub("[ーっ:〜~]", "", text)


_RESPONSE_PLAIN = {_plain(word) for word in RESPONSE_INTERJECTIONS}
_LEXICAL_PLAIN = {_plain(word) for word in LEXICAL_RESPONSES}


class _Word:
    __slots__ = ("row", "orth", "pos", "pos1", "cform", "start", "end", "ipu")

    def __init__(self, row: pd.Series):
        self.row = row
        self.orth = _text(row.get("orth"))
        self.pos = _text(row.get("pos"))
        self.pos1 = _text(row.get("pos1"))
        self.cform = _text(row.get("cForm"))
        self.start = row.get("startTime")
        self.end = row.get("endTime")
        self.ipu = row.get("IPUID")

    @property
    def interjection(self) -> bool:
        """付録 A の感動詞か（フィラーは除く）。"""
        return self.pos == "感動詞" and self.pos1 != "フィラー" and _plain(self.orth) in _RESPONSE_PLAIN

    @property
    def filler(self) -> bool:
        return self.pos == "感動詞" and self.pos1 == "フィラー"

    @property
    def final_particle(self) -> bool:
        return self.pos == "助詞" and self.pos1 == "終助詞"

    @property
    def conjunction(self) -> bool:
        return self.pos == "接続詞" or self.orth in CONJUNCTIONS and self.pos not in {"助詞", "助動詞"}

    @property
    def attaches(self) -> bool:
        """前の語に付いて続く語か（助詞・助動詞・接尾辞・非自立の動詞など）。"""
        if self.pos in {"助詞", "助動詞", "接尾辞"}:
            return True
        if self.pos == "形状詞" and self.pos1 == "助動詞語幹":
            return True
        return self.pos in {"動詞", "形容詞"} and self.pos1 == "非自立可能"


def _core(words: list[_Word], i: int) -> tuple[_Word, bool]:
    """末尾の終助詞の連鎖を除いた、文末表現の中心の語と、終助詞が付いているか。"""
    k = i
    while k > 0 and words[k].final_particle:
        k -= 1
    return words[k], k < i


def _sentence_end(core: _Word, has_particle: bool) -> bool:
    if core.pos == "助詞" and core.pos1 == "準体助詞" and core.orth == "の":
        return True  # 「行くの」「あるの？」の「の」（終助詞にあたる）
    if core.pos not in PREDICATE_POS:
        return False
    if has_particle:
        return not core.cform.startswith(NON_FINAL_FORMS)
    return core.cform.startswith(FINAL_FORMS)


def _weak_clause(core: _Word, has_particle: bool) -> bool:
    if core.pos == "助詞" and core.pos1 == "接続助詞":
        return core.orth in WEAK_CONJUNCTIVE
    if core.pos == "助動詞" and core.orth == "で" and core.cform.startswith("連用形"):
        return True
    return core.orth in WEAK_CLAUSE_ENDINGS and not has_particle


def _conjunction_at(words: list[_Word], j: int) -> bool:
    """語 j から接続詞（相当表現）が始まるか。「だから」「ですけど」のように助動詞＋助詞に分かれたものも含める。"""
    word = words[j]
    if word.conjunction:
        return True
    if word.orth in {"だ", "です", "でし", "だっ"} and j + 1 < len(words):
        after = words[j + 1]
        return after.ipu == word.ipu and word.orth + after.orth in CONJUNCTIONS | {"だって", "でしたら", "だったら"}
    return False


def _lexical_response(unit: list[_Word]) -> bool:
    return _plain("".join(w.orth for w in unit if not w.filler)) in _LEXICAL_PLAIN


def _syntactic_boundary(words: list[_Word], i: int, unit_start: int, turn: bool) -> str | None:
    """語 i の後が統語的境界か。次の語が前に付いて続くときは、まだ文末表現の途中とみなす。"""
    word, after = words[i], words[i + 1]
    if after.final_particle or (after.attaches and after.orth not in QUOTE_MARKERS and not _conjunction_at(words, i + 1)):
        return None
    core, has_particle = _core(words, i)
    if core.pos == "助詞" and core.pos1 == "接続助詞" and core.orth in STRONG_CONJUNCTIVE:
        return "STRONG_CLAUSE"
    if _sentence_end(core, has_particle):
        if after.orth in QUOTE_MARKERS:
            return None  # 引用節の末尾
        return "SENTENCE_END"
    if _weak_clause(core, has_particle):
        if after.interjection or _conjunction_at(words, i + 1) or turn:
            return "WEAK_CLAUSE"
        return None
    if (_lexical_response(words[unit_start:i + 1]) and not after.attaches and after.pos != "動詞"
            and _plain(after.orth) not in _LEXICAL_PLAIN and after.orth not in {"いう", "言う"}):
        return "RESPONSE"
    return None


def _boundary(words: list[_Word], i: int, unit_start: int, turn: bool) -> str | None:
    word, after = words[i], words[i + 1]
    same_ipu = after.ipu == word.ipu
    # R 境界: 感動詞の連なりの後
    if word.interjection:
        # 同じ感動詞の繰り返し（「うんうんうん」）だけを 1 単位にまとめる
        repeated = after.interjection and same_ipu and _plain(after.orth) == _plain(word.orth)
        return None if repeated else "INTERJECTION"
    if word.filler:
        return "TURN" if turn and not same_ipu else None
    syntactic = _syntactic_boundary(words, i, unit_start, turn)
    if syntactic:
        return syntactic
    if same_ipu:
        return None
    if turn:
        return "TURN"
    if after.final_particle or (after.pos == "助動詞" and after.cform.startswith(FINAL_FORMS + ("連用形",))):
        return "ADDITION"  # 述語末への付け足し（「スローラブ／だよね」）
    unit_text = "".join(w.orth for w in words[unit_start:i + 1])
    if unit_text.endswith(TOPIC_MARKERS) and len(unit_text) > 3:
        return "TOPIC"
    return None


def _ipu_table(df: pd.DataFrame) -> pd.DataFrame:
    """話者交替の判定に使う、IPU ごとの開始・終了時刻と、あいづちだけの IPU か。"""
    rows = []
    for (filename, speaker, ipu), group in df.groupby(["filename", "speaker", "IPUID"], sort=False, dropna=False):
        words = [_Word(row) for _, row in group.iterrows()]
        content = [w for w in words if not w.filler]
        backchannel = bool(content) and len(content) <= BACKCHANNEL_MAX_WORDS and (
            all(w.interjection for w in content) or _lexical_response(content)
        )
        rows.append({"filename": filename, "speaker": speaker, "start": group["startTime"].min(),
                     "end": group["endTime"].max(), "backchannel": backchannel})
    return pd.DataFrame(rows, columns=["filename", "speaker", "start", "end", "backchannel"])


def _turn_change(turns: pd.DataFrame, end, next_start) -> bool:
    """語の終わりから次の語の始まりまでに、ほかの話者があいづちでない発話を始めたか。"""
    if turns.empty or pd.isna(end) or pd.isna(next_start):
        return False
    starts = turns["start"]
    return bool(((starts >= end - TURN_OVERLAP) & (starts < next_start)).any())


def _timecode_digits_from_word_ids(df_word: pd.DataFrame) -> int:
    """LUU の ID を語の ID と同じ桁数にするため、wordID（秒の整数部 + ミリ秒3桁 + 話者）から桁数を読み取る。"""
    if df_word.empty or "wordID" not in df_word.columns:
        return timecode_integer_digits(0.0)
    sample = df_word.dropna(subset=["wordID", "speaker"]).iloc[0]
    return len(str(sample["wordID"])) - len(str(sample["speaker"])) - 3


def build_luus(df_word: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """語の表（word.csv に IPUID・nth・len を足したもの）から、LUU と語との対応を作る。

    話者ごとに語を時刻順に並べ、語と語のあいだごとに、区切るかどうかを規則で決める。
    ほかの話者の発話は、話者交替（あいづちを除く）が起きたかを見るためだけに使う。
    """
    if df_word.empty:
        return pd.DataFrame(columns=LUU_COLUMNS), pd.DataFrame(columns=WORD2LUU_COLUMNS)

    id_digits = _timecode_digits_from_word_ids(df_word)
    df = df_word.reset_index(drop=True)
    ipus = _ipu_table(df)
    luu_rows, word2luu_rows = [], []

    for (filename, speaker), group in df.groupby(["filename", "speaker"], sort=False, dropna=False):
        group = group.sort_values(["startTime", "endTime"], kind="stable")
        turns = ipus[(ipus["filename"] == filename) & (ipus["speaker"] != speaker) & ~ipus["backchannel"]]
        words = [_Word(row) for _, row in group.iterrows()]
        unit_start = 0
        for i, word in enumerate(words):
            if i + 1 == len(words):
                boundary = "END"
            else:
                turn = _turn_change(turns, word.end, words[i + 1].start)
                boundary = _boundary(words, i, unit_start, turn)
            if boundary:
                _flush(words[unit_start:i + 1], boundary, _text(speaker), id_digits, luu_rows, word2luu_rows)
                unit_start = i + 1

    df_luu = pd.DataFrame(luu_rows, columns=LUU_COLUMNS).sort_values(["startTime", "speaker"], kind="stable")
    return df_luu.reset_index(drop=True), pd.DataFrame(word2luu_rows, columns=WORD2LUU_COLUMNS)


def _flush(words: list[_Word], boundary: str, speaker: str, id_digits: int, luu_rows: list, word2luu_rows: list) -> None:
    starts = [w.start for w in words if pd.notna(w.start)]
    ends = [w.end for w in words if pd.notna(w.end)]
    start = min(starts) if starts else pd.NA
    luu_id = f"{float_to_timecode(start, id_digits)}{speaker}" if starts else f"unknown{speaker}{len(luu_rows) + 1}"
    first = words[0].row
    content = [w for w in words if not w.filler]
    luu_rows.append({
        "filename": first["filename"],
        "speaker": speaker,
        "tier": f"LUU_{speaker}",
        "luuID": luu_id,
        "startTime": start,
        "endTime": max(ends) if ends else pd.NA,
        "luu": "".join(w.orth for w in words),
        # R: 感動詞だけの単位、L: それ以外（F・X は書き起こしからは決められない）
        "luuType": "R" if content and all(w.interjection for w in content) else "L",
        "boundaryType": boundary,
        "IPUCount": len({w.ipu for w in words}),
        "wordCount": len(words),
    })
    for w in words:
        row = w.row
        word2luu_rows.append({
            "filename": row["filename"], "speaker": row["speaker"], "wordID": row["wordID"], "IPUID": row["IPUID"],
            "luuID": luu_id, "startTime": row["startTime"], "endTime": row["endTime"], "orth": row["orth"],
            "nth": row["nth"], "len": row["len"],
        })


def build_luus_from_word_csv(input_csv_path: str | Path, output_dir: str | Path | None = None) -> dict[str, pd.DataFrame | Path]:
    source = Path(input_csv_path).expanduser().resolve()
    df_word = pd.read_csv(source)
    missing = [column for column in ("IPUID", "nth", "len") if column not in df_word]
    if missing:
        keys = ["filename", "wordID"]
        mapping = pd.read_csv(source.with_name("word2IPU.csv"))
        # 同一 ID の語があるときも、書き出された順番で対応付ける。
        for table in (df_word, mapping):
            table["_occurrence"] = table.groupby(keys, dropna=False).cumcount()
        keys.append("_occurrence")
        df_word = df_word.merge(mapping[keys + missing], on=keys, how="left", validate="one_to_one")
        if df_word[missing].isna().any().any() or len(df_word) != len(mapping):
            raise ValueError("word.csv と word2IPU.csv の対応が一致しません")
        df_word = df_word.drop(columns="_occurrence")
    target_dir = Path(output_dir).expanduser().resolve() if output_dir else source.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    df_luu, df_word2luu = build_luus(df_word)
    luu_csv = target_dir / "luu.csv"
    word2luu_csv = target_dir / "word2luu.csv"

    df_luu.to_csv(luu_csv, encoding="utf-8_sig", index=False)
    df_word2luu.to_csv(word2luu_csv, encoding="utf-8_sig", index=False)

    return {
        "luu_csv": luu_csv,
        "word2luu_csv": word2luu_csv,
        "luu_df": df_luu,
        "word2luu_df": df_word2luu,
    }
