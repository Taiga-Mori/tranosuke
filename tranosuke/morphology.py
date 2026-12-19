from pathlib import Path
import re

import MeCab
import numpy as np
import pandas as pd
from tranosuke.config import get_app_paths
from tranosuke.kana import hiragana_to_katakana, katakana_to_hepburn


def kana_to_roman(kana: str) -> str:
    return katakana_to_hepburn(kana)


def kana_to_phonemes(kana: str) -> str:
    # ローマ字では「ン＋ヤ行」と「ニャ行」が区別できない（キンヨー/kinyoo）ため、「ン」は仮名の段階で N にする
    # 「ンー」の長音は撥音を伸ばしたものとして N を重ねる
    kana = re.sub("[ンん]ー+", lambda match: "ン" * len(match.group(0)), kana)
    tokens = []
    for index, piece in enumerate(re.split("[ンん]", kana)):
        if index > 0:
            tokens.append("N")
        phonemes = _kana_piece_to_phonemes(piece)
        if phonemes:
            tokens.append(phonemes)
    return " ".join(tokens)


def _kana_piece_to_phonemes(kana: str) -> str:
    # ヘボン式では語末の「ッ」を "tsu" と書くため、切り離して促音 cl として付け足す
    # pydomino は cl → cl の遷移を受け付けないので、連続していても cl は1つにする
    stripped = kana.rstrip("ッっ")
    trailing_cl = ["cl"] if len(stripped) < len(kana) else []
    phonemes = roman_to_phonemes(kana_to_roman(stripped)) if stripped else ""
    return " ".join([item for item in [phonemes] if item] + trailing_cl)


def roman_to_phonemes(roman: str) -> str:
    text = roman.strip().lower()
    vowels = set("aiueo")
    two_onsets = {"ky", "gy", "sh", "ch", "ny", "hy", "by", "py", "my", "ry", "ts"}
    consonants = set("bcdfghjklmnpqrstvwxyz")

    tokens = []
    index = 0
    while index < len(text):
        # ヘボン式は「ン＋母音/ヤ行」を "gin'iro" のように区切る。n は直後の ' により撥音 N になるので ' 自体は捨てる
        if text[index] == "'":
            index += 1
            continue

        if text[index] == "n":
            if index + 1 == len(text) or (text[index + 1] not in vowels and text[index + 1] != "y"):
                tokens.append("N")
                index += 1
                continue

        # ヘボン式では「っち」が "tchi" になるため、"tch" の t も促音として扱う
        if (
            index + 1 < len(text)
            and (text[index] == text[index + 1] or text[index:index + 3] == "tch")
            and text[index] in consonants
            and text[index] != "n"
        ):
            tokens.append("cl")
            index += 1
            continue

        if index + 2 < len(text):
            onset = text[index:index + 2]
            vowel = text[index + 2]
            if onset in two_onsets and vowel in vowels:
                tokens.extend([onset, vowel])
                index += 3
                continue

        if index + 1 < len(text):
            consonant = text[index]
            vowel = text[index + 1]
            if consonant in consonants and vowel in vowels:
                tokens.extend([consonant, vowel])
                index += 2
                continue

        if text[index] in vowels:
            tokens.append(text[index])
            index += 1
            continue

        tokens.append(text[index])
        index += 1

    return " ".join(tokens)


# _parse_morphemes が作る形態素リストの位置: 0 表層形(orth), 9 発音形(pron), 10 音素
# 8 の ruby は語彙素読みなので、引き延ばしでは変えない
SURFACE_INDEX, PRON_INDEX, PHONEMES_INDEX = 0, 9, 10


def _pron_to_phonemes(pron: str) -> str:
    phonemes = kana_to_phonemes(pron)
    if re.search(r"[^A-Za-z ]", phonemes):
        return ""
    return phonemes


def _append_prolongation(morpheme: list, prolongation: str) -> None:
    for index in [SURFACE_INDEX, PRON_INDEX]:
        if isinstance(morpheme[index], str):
            morpheme[index] += prolongation
    morpheme[PHONEMES_INDEX] = _pron_to_phonemes(morpheme[PRON_INDEX])


def _parse_morphemes(text: str, tagger) -> list:
    node = tagger.parseToNode(text)
    morphemes = []

    while node:
        surface = node.surface
        morpheme = node.feature.split(",")
        morpheme.insert(0, surface)

        if morpheme[1] != "BOS/EOS":
            if len(morpheme) >= 15:
                morpheme = [morpheme[i] for i in [0, 1, 2, 3, 4, 6, 5, 8, 7, 10]]
            else:
                morpheme = [morpheme[i] for i in [0, 1, 2, 3, 4]] + [np.nan for _ in range(5)]

            morpheme = [np.nan if value == "*" else value for value in morpheme]
            if pd.isna(morpheme[-1]):
                # 辞書に無い語（未知語）は発音形が無いので、表層形のかなを読みとして使う。
                # 漢字などは読めないので残り、_pron_to_phonemes で音素なしになる
                morpheme[-1] = hiragana_to_katakana(morpheme[0])

            if re.fullmatch("ー+", morpheme[0]):
                # 単独の伸ばし棒は直前の形態素の引き延ばしとして連結する（先頭にある場合は伸ばす対象がないので捨てる）
                if morphemes:
                    _append_prolongation(morphemes[-1], morpheme[0])
                node = node.next
                continue

            morpheme.append(_pron_to_phonemes(morpheme[-1]))
            morphemes.append(morpheme)

        node = node.next

    length = len(morphemes)
    for nth, morpheme in enumerate(morphemes, start=1):
        morpheme.append(nth)
        morpheme.append(length)

    return morphemes


def _resolve_mecab_dictionary_path(dic_path: Path) -> Path:
    if (dic_path / "dicrc").exists():
        return dic_path

    for child in dic_path.iterdir():
        if child.is_dir() and (child / "dicrc").exists():
            return child

    return dic_path


def analyze_ipus(df_ipu: pd.DataFrame) -> pd.DataFrame:
    """
    Convert IPU rows into morpheme rows with phoneme strings.
    """
    paths = get_app_paths()
    # MeCab は引数の「\」を取り除くので、Windows でも「/」区切りの文字列で渡す
    # （Path に戻すと Windows では「\」に戻ってしまう）
    dic_path = Path(_resolve_mecab_dictionary_path(paths.unidic_dir)).as_posix()

    # mecabrc が無くても動くよう、-r には辞書の dicrc を渡す（/dev/null は Windows に無い）
    tagger = MeCab.Tagger(f"-r {dic_path}/dicrc -d {dic_path}")
    tagger.parse("")

    rows = []
    for _, ipu_row in df_ipu.iterrows():
        if not pd.notna(ipu_row["IPU"]) or not str(ipu_row["IPU"]).strip():
            continue
        morphemes = _parse_morphemes(ipu_row["IPU"], tagger)
        rows.extend(
            [[ipu_row["filename"], ipu_row["speaker"], ipu_row["IPUID"]] + item for item in morphemes]
        )

    return pd.DataFrame(
        rows,
        columns=[
            "filename",
            "speaker",
            "IPUID",
            "orth",
            "pos",
            "pos1",
            "pos2",
            "pos3",
            "cForm",
            "cType",
            "lemma",
            "ruby",
            "pron",
            "phonemes",
            "nth",
            "len",
        ],
    )


def analyze_ipu_csv(input_csv_path: str | Path, output_csv_path: str | Path | None = None) -> tuple[Path, pd.DataFrame]:
    source = Path(input_csv_path).expanduser().resolve()
    df_ipu = pd.read_csv(source)
    df_morph = analyze_ipus(df_ipu)
    target = Path(output_csv_path).expanduser().resolve() if output_csv_path else source.with_name("morpheme.csv")
    df_morph.to_csv(target, encoding="utf-8_sig", index=False)
    return target, df_morph
