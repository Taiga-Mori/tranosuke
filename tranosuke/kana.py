"""かなの変換（ひらがな→カタカナ、カタカナ→ヘボン式ローマ字）。

形態素の発音形（カタカナ）を音素列にするための、ローマ字への変換だけを行う。
漢字の読みは扱わない（読みは MeCab と UniDic-CSJ が付ける）。
"""

import re

_HIRAGANA = re.compile("[ぁ-ゖゝゞ]")

# 2文字で1つの音になる組（拗音と外来音）。ここに無い組は1文字ずつ変換する
_DIGRAPHS = {
    "キャ": "kya", "キュ": "kyu", "キョ": "kyo",
    "ギャ": "gya", "ギュ": "gyu", "ギョ": "gyo",
    "シャ": "sha", "シュ": "shu", "ショ": "sho",
    "ジャ": "ja", "ジュ": "ju", "ジョ": "jo",
    "チャ": "cha", "チュ": "chu", "チョ": "cho", "チェ": "che",
    "ヂャ": "ja", "ヂュ": "ju", "ヂョ": "jo",
    "ニャ": "nya", "ニュ": "nyu", "ニョ": "nyo",
    "ヒャ": "hya", "ヒュ": "hyu", "ヒョ": "hyo",
    "ビャ": "bya", "ビュ": "byu", "ビョ": "byo",
    "ピャ": "pya", "ピュ": "pyu", "ピョ": "pyo",
    "ミャ": "mya", "ミュ": "myu", "ミョ": "myo",
    "リャ": "rya", "リュ": "ryu", "リョ": "ryo",
    "ファ": "fa", "フィ": "fi", "フェ": "fe", "フォ": "fo",
    "ヴァ": "va", "ヴィ": "vi", "ヴェ": "ve", "ヴォ": "vo",
    "ディ": "di",
}

_MONOGRAPHS = {
    "ア": "a", "イ": "i", "ウ": "u", "エ": "e", "オ": "o",
    "カ": "ka", "キ": "ki", "ク": "ku", "ケ": "ke", "コ": "ko",
    "ガ": "ga", "ギ": "gi", "グ": "gu", "ゲ": "ge", "ゴ": "go",
    "サ": "sa", "シ": "shi", "ス": "su", "セ": "se", "ソ": "so",
    "ザ": "za", "ジ": "ji", "ズ": "zu", "ゼ": "ze", "ゾ": "zo",
    "タ": "ta", "チ": "chi", "ツ": "tsu", "テ": "te", "ト": "to",
    "ダ": "da", "ヂ": "ji", "ヅ": "zu", "デ": "de", "ド": "do",
    "ナ": "na", "ニ": "ni", "ヌ": "nu", "ネ": "ne", "ノ": "no",
    "ハ": "ha", "ヒ": "hi", "フ": "fu", "ヘ": "he", "ホ": "ho",
    "バ": "ba", "ビ": "bi", "ブ": "bu", "ベ": "be", "ボ": "bo",
    "パ": "pa", "ピ": "pi", "プ": "pu", "ペ": "pe", "ポ": "po",
    "マ": "ma", "ミ": "mi", "ム": "mu", "メ": "me", "モ": "mo",
    "ヤ": "ya", "ユ": "yu", "ヨ": "yo",
    "ラ": "ra", "リ": "ri", "ル": "ru", "レ": "re", "ロ": "ro",
    "ワ": "wa", "ヰ": "i", "ヱ": "e", "ヲ": "wo", "ン": "n",
    "ヴ": "vu", "ヵ": "ka", "ヶ": "ke",
    # 小書きの文字は、組にならないときは普通の大きさの文字と同じに読む
    "ァ": "a", "ィ": "i", "ゥ": "u", "ェ": "e", "ォ": "o",
    "ャ": "ya", "ュ": "yu", "ョ": "yo", "ヮ": "wa",
}

_VOWELS = "aiueo"
# 「ッ」の次がこれらの文字のときだけ子音を重ねる（それ以外は "tsu" と書く）。
# 以前使っていた pykakasi と同じ音素列になるように合わせている（ナ行・マ行・ゼなどは重ねない）
_GEMINATE_BEFORE = set(
    "カガキギクグケゲコゴサザシジスズセソゾタダチヂツヅテデトド"
    "ハバパヒビピフブプヘベペホボポヤユヨラリルレロヴ"
)


def hiragana_to_katakana(text: str) -> str:
    """ひらがなをカタカナにする（ほかの文字はそのまま）。"""
    return _HIRAGANA.sub(lambda match: chr(ord(match.group(0)) + 0x60), text)


def katakana_to_hepburn(kana: str) -> str:
    """カタカナ（ひらがなも可）をヘボン式のローマ字にする。

    - 「ー」は直前の母音を繰り返す（前に母音が無ければ "-"）。
    - 「ッ」は次の音の最初の子音を重ねる（「チ」の前は t）。語末や母音の前では "tsu"。
    - 表に無い文字はそのまま残す。
    """
    kana = hiragana_to_katakana(kana)
    # (元のかな, ローマ字)。「ッ」と「ー」は前後が決まってから下で置き換える
    pieces: list[tuple[str, str]] = []
    index = 0
    while index < len(kana):
        pair = kana[index:index + 2]
        if pair in _DIGRAPHS:
            pieces.append((pair, _DIGRAPHS[pair]))
            index += 2
        else:
            pieces.append((kana[index], _MONOGRAPHS.get(kana[index], kana[index])))
            index += 1

    roman: list[str] = []
    for position, (source, piece) in enumerate(pieces):
        if source == "ッ":
            following_kana, following = pieces[position + 1] if position + 1 < len(pieces) else ("", "")
            if following_kana[:1] not in _GEMINATE_BEFORE:
                roman.append("tsu")
            elif following.startswith("ch"):
                roman.append("t")
            else:
                roman.append(following[0])
        elif source == "ー":
            previous = "".join(roman)
            roman.append(previous[-1] if previous and previous[-1] in _VOWELS else "-")
        else:
            roman.append(piece)
    return "".join(roman)


def _build_romaji_to_katakana() -> dict[str, str]:
    """ヘボン式ローマ字 → カタカナ（同じ読みが複数あるときは、普通に使う方: ジ・ズ・イ・エ・オ など）。"""
    table: dict[str, str] = {"N": "ン", "cl": "ッ"}
    for source in (_DIGRAPHS, _MONOGRAPHS):
        for kana, romaji in source.items():
            if kana in "ァィゥェォャュョヮヰヱヵヶ":
                continue
            table.setdefault(romaji, kana)
    return table


_ROMAJI_TO_KATAKANA = _build_romaji_to_katakana()


def phonemes_to_katakana(phonemes: list[str]) -> str:
    """1 モーラ分の音素（["ky", "a"] など）をカタカナにする。表に無いものは音素をつなげたまま返す。"""
    romaji = "".join(phonemes)
    return _ROMAJI_TO_KATAKANA.get(romaji, romaji)
