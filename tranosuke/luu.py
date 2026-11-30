from pathlib import Path

import pandas as pd

from tranosuke.utils import float_to_timecode, timecode_integer_digits


INTERJECTION_WORDS = {
    "ああ", "あー", "あーん", "あい", "あっ", "あ", "あら", "うーん", "うん", "うお", "うむ", "うわ",
    "ええ", "えー", "えっ", "え", "おい", "おーい", "おお", "おー", "おっ", "お", "ね", "ねえ", "はあ",
    "はー", "はい", "ふう", "ふー", "ふむ", "ふむふむ", "ふん", "ふんふん", "ふーん", "へい", "へー",
    "へえ", "ほい", "ほう", "ほー", "ほほう", "ほほー", "まあ", "まー", "むむ", "もう", "もー",
    "もしもし", "いや", "やあ", "わあ", "わー", "わあい", "わーい", "わあん", "わーん",
}
CONNECTIVE_WORDS = {
    "あと", "あるいは", "一方", "が", "かといって", "けど", "けれど", "けれども", "けども", "さて",
    "さらに", "しかし", "しかしながら", "しかも", "したがって", "すなわち", "すると", "そこで",
    "そして", "それか", "それから", "それじゃ", "それで", "それとは", "それとも", "ただ", "とくに",
    "ところが", "ところで", "といっても", "とすると", "と同時に", "なお", "なおかつ", "なんですが",
    "なんですけど", "なんですけれど", "ほいから", "ほんじゃ", "ほんで",
}
HIGH_INDEPENDENCE_ENDINGS = {"が", "けど", "けども", "けれど", "けれども", "し"}
LOW_INDEPENDENCE_ENDINGS = {
    "から", "ので", "んで", "たら", "で", "て", "っていう", "とか", "みたいな", "ような", "ながら",
}
END_PARTICLES = {"ね", "よ", "か", "な", "の", "さ", "じゃん", "っけ", "もん", "かしら", "わ", "や", "ん", "ぜ", "ぞ", "け"}
LEXICAL_AIZUCHI = {"そうそう", "そうか", "なるほど", "まあね", "ね"}
SENTENCE_FINAL_SUFFIXES = (
    "ですね",
    "ですよ",
    "ですよね",
    "ですか",
    "でしょう",
    "でしょうね",
    "ますね",
    "ました",
    "ましたね",
    "じゃないですか",
)


def _join_surface(words: pd.DataFrame) -> str:
    return "".join(str(value) for value in words["orth"].tolist() if pd.notna(value))


def _normalize(value) -> str:
    return str(value).strip() if pd.notna(value) else ""


def _starts_with_interjection_or_connective(next_words: pd.DataFrame | None) -> bool:
    if next_words is None or next_words.empty:
        return False
    first = _normalize(next_words.iloc[0]["orth"])
    return first in INTERJECTION_WORDS or first in CONNECTIVE_WORDS


def _is_interjection_only(ipu_words: pd.DataFrame) -> bool:
    orths = [_normalize(value) for value in ipu_words["orth"].tolist()]
    if not orths:
        return False
    return all(word in INTERJECTION_WORDS for word in orths)


def _is_explicit_sentence_final(words: pd.DataFrame, next_words: pd.DataFrame | None = None) -> bool:
    if words.empty:
        return False

    surface = _join_surface(words)
    last = words.iloc[-1]
    last_orth = _normalize(last["orth"])
    last_pos = _normalize(last["pos"])
    last_pos1 = _normalize(last["pos1"])
    next_orth = "" if next_words is None or next_words.empty else _normalize(next_words.iloc[0]["orth"])

    if surface in LEXICAL_AIZUCHI:
        return True
    if last_orth in END_PARTICLES:
        return True
    if last_pos == "助詞" and last_pos1 == "終助詞":
        return True
    if any(surface.endswith(suffix) for suffix in SENTENCE_FINAL_SUFFIXES):
        return True
    if last_pos == "助動詞" and next_orth not in END_PARTICLES | HIGH_INDEPENDENCE_ENDINGS | LOW_INDEPENDENCE_ENDINGS:
        return True
    if last_pos in {"名詞", "副詞"} and len(words) == 1 and next_orth in {"", "あの", "えっと", "えーと"}:
        return True

    if len(words) >= 2:
        prev = words.iloc[-2]
        prev_pos = _normalize(prev["pos"])
        if last_orth in END_PARTICLES and prev_pos in {"動詞", "形容詞", "助動詞", "名詞", "副詞"}:
            return True

    return False


def _is_topic_intro(ipu_words: pd.DataFrame) -> bool:
    orths = [_normalize(value) for value in ipu_words["orth"].tolist()]
    if len(orths) < 2:
        return False
    tail2 = "".join(orths[-2:])
    tail3 = "".join(orths[-3:]) if len(orths) >= 3 else ""
    return tail2 in {"のは", "ことは"} or tail3 in {"というのは", "っていうのは"}


def _is_summary_intro(next_words: pd.DataFrame | None) -> bool:
    if next_words is None or next_words.empty:
        return False
    text = _join_surface(next_words.iloc[:3])
    return any(text.startswith(prefix) for prefix in {"つまり", "要するに", "というわけ", "ってわけ", "反省", "結局"})


def _summarize_ipus_from_words(df_word: pd.DataFrame) -> pd.DataFrame:
    summaries = []
    for ipu_id, group in df_word.sort_values(["startTime", "endTime", "wordID"]).groupby("IPUID", sort=False):
        valid_starts = group["startTime"].dropna()
        valid_ends = group["endTime"].dropna()
        summaries.append(
            {
                "filename": group.iloc[0]["filename"],
                "speaker": group.iloc[0]["speaker"],
                "IPUID": ipu_id,
                "startTime": valid_starts.min() if not valid_starts.empty else pd.NA,
                "endTime": valid_ends.max() if not valid_ends.empty else pd.NA,
                "IPU": _join_surface(group),
                "wordCount": len(group),
            }
        )
    return pd.DataFrame(summaries)


def _decide_boundary(
    current_words: pd.DataFrame,
    next_words: pd.DataFrame | None,
    current_summary: pd.Series,
    next_summary: pd.Series | None,
) -> tuple[bool, str]:
    if next_summary is None:
        return True, "END"

    speaker_changed = _normalize(current_summary["speaker"]) != _normalize(next_summary["speaker"])
    last_orth = _normalize(current_words.iloc[-1]["orth"]) if not current_words.empty else ""

    if _is_interjection_only(current_words):
        return True, "R"
    if last_orth in HIGH_INDEPENDENCE_ENDINGS:
        return True, "L_SYNTACTIC_HIGH_SUBORDINATE"
    if last_orth in LOW_INDEPENDENCE_ENDINGS and (speaker_changed or _starts_with_interjection_or_connective(next_words)):
        return True, "L_SYNTACTIC_LOW_SUBORDINATE"
    if _is_topic_intro(current_words):
        return True, "L_DISCOURSE_TOPIC"
    if _is_summary_intro(next_words):
        return True, "L_DISCOURSE_SUMMARY"
    if _is_explicit_sentence_final(current_words, next_words):
        return True, "L_SYNTACTIC_FINAL"
    if speaker_changed:
        return True, "L_INTERACTION_TURN"
    return False, "CONTINUE"


def _timecode_digits_from_word_ids(df_word: pd.DataFrame) -> int:
    """LUU の ID を語の ID と同じ桁数にするため、wordID（秒の整数部 + ミリ秒3桁 + 話者）から桁数を読み取る。"""
    if df_word.empty or "wordID" not in df_word.columns:
        return timecode_integer_digits(0.0)
    sample = df_word.dropna(subset=["wordID", "speaker"]).iloc[0]
    return len(str(sample["wordID"])) - len(str(sample["speaker"])) - 3


def build_luus(df_word: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build heuristic LUUs from word timing and part-of-speech information.

    LUU boundaries are evaluated at word positions, not only at IPU boundaries,
    because sentence-final expressions can occur inside a single IPU.
    """
    id_digits = _timecode_digits_from_word_ids(df_word)
    if df_word.empty:
        empty_luu = pd.DataFrame(
            columns=["filename", "speaker", "tier", "luuID", "startTime", "endTime", "luu", "boundaryType", "IPUCount", "wordCount"]
        )
        empty_word_map = pd.DataFrame(
            columns=["filename", "speaker", "wordID", "IPUID", "luuID", "startTime", "endTime", "orth", "nth", "len"]
        )
        return empty_luu, empty_word_map

    df_word_sorted = df_word.sort_values(["startTime", "endTime", "wordID"]).reset_index(drop=True)

    luu_rows = []
    word2luu_rows = []
    current_word_rows: list[pd.Series] = []

    def flush(boundary_type: str) -> None:
        if not current_word_rows:
            return

        luu_words = pd.DataFrame(current_word_rows)
        speaker = _normalize(luu_words.iloc[0]["speaker"])
        valid_starts = luu_words["startTime"].dropna()
        valid_ends = luu_words["endTime"].dropna()
        luu_start = valid_starts.min() if not valid_starts.empty else pd.NA
        luu_end = valid_ends.max() if not valid_ends.empty else pd.NA
        luu_id = f"{float_to_timecode(luu_start, id_digits)}{speaker}" if pd.notna(luu_start) else f"unknown{speaker}{len(luu_rows)+1}"
        luu_text = _join_surface(luu_words)

        luu_rows.append(
            {
                "filename": luu_words.iloc[0]["filename"],
                "speaker": speaker,
                "tier": f"LUU_{speaker}",
                "luuID": luu_id,
                "startTime": luu_start,
                "endTime": luu_end,
                "luu": luu_text,
                "boundaryType": boundary_type,
                "IPUCount": luu_words["IPUID"].nunique(),
                "wordCount": len(luu_words),
            }
        )

        for _, word_row in luu_words.iterrows():
            word2luu_rows.append(
                {
                    "filename": word_row["filename"],
                    "speaker": word_row["speaker"],
                    "wordID": word_row["wordID"],
                    "IPUID": word_row["IPUID"],
                    "luuID": luu_id,
                    "startTime": word_row["startTime"],
                    "endTime": word_row["endTime"],
                    "orth": word_row["orth"],
                    "nth": word_row["nth"],
                    "len": word_row["len"],
                }
            )

    for index, word_row in df_word_sorted.iterrows():
        current_word_rows.append(word_row)
        current_words = pd.DataFrame(current_word_rows)
        next_word = df_word_sorted.iloc[[index + 1]] if index + 1 < len(df_word_sorted) else None
        current_summary = pd.Series({"speaker": current_words.iloc[-1]["speaker"]})
        next_summary = None if next_word is None else pd.Series({"speaker": next_word.iloc[0]["speaker"]})
        should_close, boundary_type = _decide_boundary(current_words, next_word, current_summary, next_summary)

        if not should_close:
            continue

        flush(boundary_type)
        current_word_rows = []

    if current_word_rows:
        flush("END")

    df_luu = pd.DataFrame(luu_rows)
    df_word2luu = pd.DataFrame(word2luu_rows)
    return df_luu, df_word2luu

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
