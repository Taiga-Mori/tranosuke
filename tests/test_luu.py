"""LUU の規則（発話単位ラベリングマニュアル v2.1 の「長い発話単位」）のテスト。"""
import pandas as pd

from tranosuke.luu import build_luus


def _words(*ipus, speaker="A", start=0.0):
    """IPU ごとの (語, 品詞, 細分類, 活用形) の並びから、語の表を作る。IPU のあいだは 0.5 秒あける。"""
    rows, t = [], start
    for n, ipu in enumerate(ipus):
        for orth, pos, pos1, cform in ipu:
            rows.append({"filename": "demo", "speaker": speaker, "wordID": f"{t:07.3f}{speaker}".replace(".", ""),
                         "IPUID": f"{speaker}{n}", "startTime": round(t, 3), "endTime": round(t + 0.2, 3),
                         "orth": orth, "pos": pos, "pos1": pos1, "cForm": cform, "nth": 1, "len": 1})
            t += 0.2
        t += 0.5
    return pd.DataFrame(rows)


def _units(df):
    luus, _ = build_luus(df)
    return [(row.luu, row.luuType, row.boundaryType) for row in luus.itertuples()]


UN = ("うん", "感動詞", "一般", "")
IYA = ("いや", "感動詞", "一般", "")


def test_interjections_make_their_own_units():
    df = _words([UN, UN, IYA, ("行く", "動詞", "一般", "終止形-一般")])
    assert _units(df) == [("うんうん", "R", "INTERJECTION"), ("いや", "R", "INTERJECTION"), ("行く", "L", "END")]


def test_sentence_end_but_not_inside_a_quote():
    quote = [("行く", "動詞", "一般", "終止形-一般"), ("と", "助詞", "格助詞", ""), ("思う", "動詞", "一般", "終止形-一般"),
             ("よ", "助詞", "終助詞", ""), ("あれ", "代名詞", "", "")]
    assert _units(_words(quote)) == [("行くと思うよ", "L", "SENTENCE_END"), ("あれ", "L", "END")]


def test_strong_clause_is_split():
    df = _words([("高い", "形容詞", "一般", "終止形-一般"), ("けど", "助詞", "接続助詞", ""), ("好き", "形状詞", "一般", "")])
    assert _units(df) == [("高いけど", "L", "STRONG_CLAUSE"), ("好き", "L", "END")]


def test_weak_clause_is_split_only_on_a_turn_change_or_a_conjunction():
    first = [("寒く", "形容詞", "一般", "連用形-一般"), ("て", "助詞", "接続助詞", "")]
    second = [("家", "名詞", "普通名詞", ""), ("に", "助詞", "格助詞", ""), ("いる", "動詞", "非自立可能", "終止形-一般")]
    alone = _words(first, second)
    assert _units(alone) == [("寒くて家にいる", "L", "END")]

    # 間で相手があいづちを打っただけなら、話者交替ではない
    aizuchi = _words([UN], speaker="B", start=0.45)
    assert [u for u in _units(pd.concat([alone, aizuchi])) if u[0] != "うん"] == [("寒くて家にいる", "L", "END")]

    # 相手が話し始めたら、話者交替として区切る
    reply = _words([("まじ", "名詞", "普通名詞", ""), ("で", "助動詞", "", "連用形-一般")], speaker="B", start=0.45)
    units = [u for u in _units(pd.concat([alone, reply])) if u[0] != "まじで"]
    assert units == [("寒くて", "L", "WEAK_CLAUSE"), ("家にいる", "L", "END")]

    # 同じ話者の接続詞が続いても区切る
    conj = _words(first, [("で", "接続詞", "", "")] + second)
    assert _units(conj)[0] == ("寒くて", "L", "WEAK_CLAUSE")


def test_relative_clause_is_not_split():
    df = _words([("歩い", "動詞", "一般", "連用形-イ音便"), ("て", "助詞", "接続助詞", ""), ("行ける", "動詞", "一般", "連体形-一般"),
                 ("距離", "名詞", "普通名詞", "")])
    assert _units(df) == [("歩いて行ける距離", "L", "END")]


def test_addition_after_a_pause_is_split():
    df = _words([("スローラブ", "名詞", "普通名詞", "")], [("だ", "助動詞", "", "終止形-一般"), ("よね", "助詞", "終助詞", "")])
    assert _units(df) == [("スローラブ", "L", "ADDITION"), ("だよね", "L", "END")]
