"""独立した会話テキストで学習した文字LMと、Ruby-ASR確信度を比較する。"""

import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
from statistics import fmean

from tranosuke.transcription import normalize_ipu_text


class CharacterLM:
    def __init__(self, texts, order=5):
        self.order = order
        self.vocabulary = set("".join(texts))
        self.events = [Counter() for _ in range(order)]
        self.histories = [Counter() for _ in range(order)]
        for text in texts:
            for history, char in self.positions(text):
                for n in range(order):
                    prefix = history[-n:] if n else ""
                    self.events[n][prefix + char] += 1
                    self.histories[n][prefix] += 1

    def positions(self, text):
        history = "\x02" * (self.order - 1)
        for char in text:
            char = char if char in self.vocabulary else "\x03"
            yield history, char
            history = (history + char)[1:]

    def surprise(self, text):
        for history, char in self.positions(text):
            p = 1 / (len(self.vocabulary) + 1)
            for n, (events, totals) in enumerate(zip(self.events, self.histories)):
                prefix = history[-n:] if n else ""
                p = (events[prefix + char] + 8 * p) / (totals[prefix] + 8)
            yield -math.log2(p)


def ranks(values):
    counts = Counter(values)
    rank = {}
    total = 0
    for value, count in sorted(counts.items()):
        rank[value] = total + (count - 1) / 2
        total += count
    return [rank[value] for value in values]


def summarize(rows, scores):
    errors = [int(row["saved_edits"]) for row in rows]
    num_positive = sum(edit > 0 for edit in errors)
    num_negative = len(rows) - num_positive
    positive_rank_sum = sum(rank for rank, edit in zip(ranks(scores), errors) if edit)
    auc = (positive_rank_sum - num_positive * (num_positive - 1) / 2) / (num_positive * num_negative)
    order = sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i]["id"]))
    output = {"auc": auc}
    for fraction in (0.1, 0.2, 0.5):
        selected = [errors[i] for i in order[:round(len(rows) * fraction)]]
        hits = sum(edit > 0 for edit in selected)
        output[str(fraction)] = {
            "precision": hits / len(selected), "recall": hits / num_positive,
            "edit_recall": sum(selected) / sum(errors),
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training_manifest", type=Path)
    parser.add_argument("ipu_scores", type=Path)
    args = parser.parse_args()
    texts = []
    with args.training_manifest.open() as source:
        for row in map(json.loads, source):
            text = "".join(t for t, tag in row["tokens"] if tag != "NV")
            texts.append(normalize_ipu_text(text).replace("ー", ""))
    model = CharacterLM(texts)
    with args.ipu_scores.open(encoding="utf-8-sig") as source:
        rows = [r for r in csv.DictReader(source) if r["match"] == "True" and r["normalized_hypothesis"] and r["min_p"]]
    lm = [list(model.surprise(row["normalized_hypothesis"])) for row in rows]
    asr = [-float(row["min_p"]) for row in rows]
    lm_avg = [fmean(s) for s in lm]
    lm_peak = [max(s) for s in lm]
    combined = [a + b for a, b in zip(ranks(asr), ranks(lm_avg))]
    print(json.dumps({
        "training_ipus": len(texts), "evaluation_ipus": len(rows),
        "ruby_min_probability": summarize(rows, asr),
        "lm_mean_surprisal": summarize(rows, lm_avg),
        "lm_peak_surprisal": summarize(rows, lm_peak),
        "equal_rank_sum_ruby_and_lm_mean": summarize(rows, combined),
    }, indent=2))


if __name__ == "__main__":
    main()
