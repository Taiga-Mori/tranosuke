import json
import os
import re
import sys
import unicodedata
import inspect
from collections.abc import Callable
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf
import torch
import yaml
from faster_whisper import WhisperModel
from pyannote.audio.pipelines.utils.hook import ProgressHook
from pyannote.core import Segment

from tranosuke.config import detect_device, get_app_paths, read_user_config
from tranosuke.diarization import diarize, load_diarization_pipeline
from tranosuke.media import convert_media_to_wavs, normalize_wav_volume
from tranosuke.utils import float_to_timecode, timecode_integer_digits


ProgressCallback = Callable[[float, str], None]
DEFAULT_PAUSE_THRESHOLD_MS = 200
# これより短い IPU は書き起こさない（ミリ秒）
DEFAULT_MIN_IPU_MS = 100
# single_speaker のときに全区間に付ける話者ラベル（話者名 A になる）
SINGLE_SPEAKER_LABEL = "SPEAKER_00"
# 書き起こしに残す記号（伸ばし棒）
KEPT_SYMBOLS = set("ー")
# 数字の前に付く通貨記号は、数字の後ろに読みを付ける（¥500 → 500円）
CURRENCY_PREFIXES = {"¥": "円", "￥": "円", "$": "ドル", "＄": "ドル", "€": "ユーロ", "£": "ポンド", "₩": "ウォン"}
# 数字の直後の単位記号の読み（英字の単位は後ろに英字が続かない場合だけ置き換える）
UNIT_READINGS = {
    "km": "キロメートル",
    "kg": "キログラム",
    "cm": "センチ",
    "mm": "ミリ",
    "mg": "ミリグラム",
    "ml": "ミリリットル",
    "mL": "ミリリットル",
    "m": "メートル",
    "g": "グラム",
    "L": "リットル",
    "KB": "キロバイト",
    "kB": "キロバイト",
    "MB": "メガバイト",
    "GB": "ギガバイト",
    "TB": "テラバイト",
    "kHz": "キロヘルツ",
    "MHz": "メガヘルツ",
    "GHz": "ギガヘルツ",
    "Hz": "ヘルツ",
    "kW": "キロワット",
    "W": "ワット",
    "V": "ボルト",
    "°C": "度",
    "℃": "度",
    "°F": "度",
    "℉": "度",
    "°": "度",
}
# 読み上げられる記号はカタカナ（または読みの漢字）にする
SPOKEN_SYMBOLS = {
    "%": "パーセント",
    "％": "パーセント",
    "‰": "パーミル",
    "#": "シャープ",
    "＃": "シャープ",
    "♯": "シャープ",
    "♭": "フラット",
    "@": "アットマーク",
    "＠": "アットマーク",
    "&": "アンド",
    "＆": "アンド",
    "+": "プラス",
    "＋": "プラス",
    "±": "プラスマイナス",
    "×": "カケル",
    "÷": "ワル",
    "=": "イコール",
    "＝": "イコール",
    "≠": "ノットイコール",
    "≒": "ニアリーイコール",
    "№": "ナンバー",
    "℃": "度",
    "℉": "度",
    "°": "度",
    **CURRENCY_PREFIXES,
}
NUMBER_TEXT = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CURRENCY_PATTERN = re.compile(rf"([{''.join(map(re.escape, CURRENCY_PREFIXES))}])\s*({NUMBER_TEXT})")
UNIT_PATTERN = re.compile(
    rf"({NUMBER_TEXT})\s*({'|'.join(map(re.escape, sorted(UNIT_READINGS, key=len, reverse=True)))})(?![A-Za-z])"
)
# 時刻（10:30 → 10時30分、10:00 → 10時）
TIME_PATTERN = re.compile(r"(?<![\d:：])([01]?\d|2[0-3])[:：]([0-5]\d)(?![\d:：])")
# 時刻にならない数字どうしのコロンは比（2:1 → 2対1）
RATIO_PATTERN = re.compile(r"(?<=\d)\s*[:：]\s*(?=\d)")
# 範囲（3〜5 → 3から5）
RANGE_PATTERN = re.compile(rf"({NUMBER_TEXT})\s*[〜～~]\s*(?=\d)")
TILDES = "〜～~"
KANA_PATTERN = re.compile(r"[\u3041-\u309F\u30A0-\u30FF]")
SILENCE_THRESHOLD_DB = 35.0
MIN_SPEECH_CHUNK_S = 0.05


DEFAULT_FILLER_PROMPT = (
    "あっの、あの、あの〜、あのぅ、あのう、あのぉ、あのぉ〜、あのお、あのー、"
    "あんの、あんのー、あーの、あーのー、あーんのー、あ、あぁ〜、あん、あー、"
    "あっと、あっとー、あとー、あんと、あんーっと、あーっと、あーと、あーとー、"
    "あーんと、あーんーと、い、いー、ううんっと、うんっと、うんと、うんとー、"
    "うんーと、うーんっと、うーんと、うーんとー、んっと、んっとー、んと、んとー、"
    "んーっと、んーっとー、んーと、んーとー、う、うー、うーっと、うーと、えいと、"
    "え、え〜、えええ、えー、え〜と、ええっと、ええっとっ、ええっとー、ええと、"
    "ええとー、ええーと、えっと、えっとお、えっとー、えと、えとー、えーっと、"
    "えーっとっ、えーっとー、えーと、えーとー、お、おー、こうと、そっの、その、"
    "そのう、そのー、そん、そんの、そーの、そーのー、っと、と、とー、ま、まー、"
    "ん、ん〜、んー"
)

# Whisper 以外に使える書き起こしモデル（Qwen3-ASR-1.7B を日本語向けに追加学習したもの）
# --model-name にこの名前を渡すと Qwen3-ASR で書き起こす。それ以外の名前は Whisper のモデル名として扱う
RUBY_ASR_REPO = "hshispeech/Ruby-ASR-1.7B"
QWEN_ASR_MODELS = {
    # 字幕向けに学習したもの
    "ruby-subtitle": (RUBY_ASR_REPO, "subtitle"),
    # 逐語書き起こし向けに学習したもの
    "ruby-verbatim": (RUBY_ASR_REPO, "verbatim"),
}
QWEN_ASR_BATCH_SIZE = 32
QWEN_ASR_MAX_NEW_TOKENS = 256
QWEN_ASR_LANGUAGES = {"ja": "Japanese", "en": "English"}
FURIGANA_PATTERN = re.compile(r"\[[^\]]*\]")
DEFAULT_MODEL_NAME = "ruby-subtitle"

# 利用者が自分で追加学習（FT）したモデル。モデルのフォルダに CUSTOM_MODEL_FILE を置くと選べるようになる。
# 探す場所: config.yaml の CUSTOM_ASR_MODELS に書いたフォルダ、<とらのすけのフォルダ>/models/*/、~/.tranosuke/models/*/
CUSTOM_MODEL_FILE = "tranosuke.yaml"
CUSTOM_MODEL_BACKENDS = ("qwen3-asr", "faster-whisper")
CUSTOM_MODEL_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# 後処理のあとに残っていると、形態素解析・音素アラインメントの前にタグの文字（F や L など）だけが残ってしまう記号
LEFTOVER_TAG_PATTERN = re.compile(r"[()（）\[\]［］<>＜＞{}｛｝]")


@dataclass(frozen=True)
class CustomAsrModel:
    """tranosuke.yaml に書かれた、利用者のモデルの設定。"""

    name: str
    label: str
    backend: str
    path: Path
    language: str | None = None
    max_new_tokens: int = QWEN_ASR_MAX_NEW_TOKENS
    beam_size: int = 5
    # (種類, 正規表現, 置き換え後の文字列)。種類は remove / unwrap / replace。上から順に適用する
    postprocess: tuple[tuple[str, re.Pattern, str], ...] = ()

    def clean(self, text: str) -> str:
        return apply_postprocess(text, self.postprocess)


def apply_postprocess(text: str, rules) -> str:
    for kind, pattern, replacement in rules:
        if kind == "unwrap":
            text = pattern.sub(lambda match: match.group(1) or "", text)
        else:
            text = pattern.sub(replacement, text)
    return text.strip()


def _parse_postprocess(rules, source: Path) -> tuple[tuple[str, re.Pattern, str], ...]:
    """postprocess の各項目を (種類, 正規表現, 置き換え) にする。Python のコードは書けない（正規表現だけ）。"""
    if rules is None:
        return ()
    if not isinstance(rules, list):
        raise ValueError(f"{source}: postprocess は項目のリストで書いてください")
    parsed = []
    for number, rule in enumerate(rules, start=1):
        where = f"{source}: postprocess の {number} 番目"
        if not isinstance(rule, dict):
            raise ValueError(f"{where} は「remove: 正規表現」のような形で書いてください")
        kinds = [key for key in ("remove", "unwrap", "replace") if key in rule]
        unknown = set(rule) - {"remove", "unwrap", "replace", "with"}
        if len(kinds) != 1 or unknown:
            raise ValueError(f"{where}: remove / unwrap / replace のどれか1つを書いてください（{', '.join(map(str, rule))}）")
        kind = kinds[0]
        try:
            pattern = re.compile(str(rule[kind]))
        except re.error as error:
            raise ValueError(f"{where}: 正規表現が正しくありません（{error}）") from error
        if kind == "replace":
            if "with" not in rule:
                raise ValueError(f"{where}: replace には with（置き換え後の文字列）が必要です")
            replacement = "" if rule["with"] is None else str(rule["with"])
        else:
            if "with" in rule:
                raise ValueError(f"{where}: with は replace のときだけ使えます")
            if kind == "unwrap" and pattern.groups < 1:
                raise ValueError(f"{where}: unwrap の正規表現には残す部分を ( ) で囲んだグループが必要です")
            replacement = ""
        parsed.append((kind, pattern, replacement))
    return tuple(parsed)


def load_custom_asr_model(folder: str | Path) -> CustomAsrModel:
    """モデルのフォルダの tranosuke.yaml を読む。書き方が正しくなければ ValueError。"""
    folder = Path(folder).expanduser()
    source = folder / CUSTOM_MODEL_FILE
    if not source.is_file():
        raise ValueError(f"モデルのフォルダに {CUSTOM_MODEL_FILE} がありません: {folder}")
    with open(source, "r", encoding="utf-8") as file:
        try:
            data = yaml.safe_load(file) or {}
        except yaml.YAMLError as error:
            raise ValueError(f"{source}: YAML として読めません（{error}）") from error
    if not isinstance(data, dict):
        raise ValueError(f"{source}: 「項目: 値」の形で書いてください")
    known = {"name", "label", "backend", "language", "max_new_tokens", "beam_size", "postprocess"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"{source}: 知らない項目があります: {', '.join(map(str, unknown))}")
    name = str(data.get("name") or folder.name)
    if not CUSTOM_MODEL_NAME_PATTERN.fullmatch(name):
        raise ValueError(f"{source}: name は英数字と . _ - だけで書いてください（{name}）")
    backend = data.get("backend")
    if backend not in CUSTOM_MODEL_BACKENDS:
        raise ValueError(f"{source}: backend は {' / '.join(CUSTOM_MODEL_BACKENDS)} のどれかを書いてください（{backend}）")
    for key in ("max_new_tokens", "beam_size"):
        if key in data and (not isinstance(data[key], int) or isinstance(data[key], bool) or data[key] < 1):
            raise ValueError(f"{source}: {key} は 1 以上の整数で書いてください")
    return CustomAsrModel(
        name=name,
        label=str(data.get("label") or name),
        backend=backend,
        path=folder,
        language=None if data.get("language") is None else str(data["language"]),
        max_new_tokens=data.get("max_new_tokens", QWEN_ASR_MAX_NEW_TOKENS),
        beam_size=data.get("beam_size", 5),
        postprocess=_parse_postprocess(data.get("postprocess"), source),
    )


def _custom_model_folders() -> list[Path]:
    paths = get_app_paths()
    configured = read_user_config().get("CUSTOM_ASR_MODELS") or []
    if isinstance(configured, (str, Path)):
        configured = [configured]
    folders = [Path(str(folder)).expanduser() for folder in configured]
    for parent in (paths.base_dir / "models", paths.models_dir):
        if parent.is_dir():
            folders.extend(sorted(child for child in parent.iterdir() if (child / CUSTOM_MODEL_FILE).is_file()))
    return folders


def find_custom_asr_models(errors: list[str] | None = None) -> dict[str, CustomAsrModel]:
    """利用者のモデルを名前ごとに返す。読めないものや名前が重なるものは飛ばし、理由を errors に入れる。"""
    models: dict[str, CustomAsrModel] = {}
    seen: set[Path] = set()
    for folder in _custom_model_folders():
        resolved = folder.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if not (folder / CUSTOM_MODEL_FILE).is_file():
            if errors is not None:
                errors.append(f"{folder}: {CUSTOM_MODEL_FILE} がありません")
            continue
        try:
            model = load_custom_asr_model(folder)
        except (OSError, ValueError) as error:
            if errors is not None:
                errors.append(str(error))
            continue
        if model.name in QWEN_ASR_MODELS or model.name in models:
            if errors is not None:
                errors.append(f"{folder}: 名前 {model.name} はほかのモデルと重なっているので使いません")
            continue
        models[model.name] = model
    return models


def get_custom_asr_model(model_name: str) -> CustomAsrModel | None:
    return find_custom_asr_models().get(model_name)


def merge_consecutive_turns(speaker_diarization, max_gap_s: float = 0.0) -> list[tuple[Segment, str]]:
    """同じ話者の続いた区間をつなぐ。別話者とは重なってよいので、話者ごとにつないでから時刻順に並べる。"""
    speaker_turns = sorted(
        list(speaker_diarization.itertracks(yield_label=True)),
        key=lambda item: (item[2], item[0].start),
    )
    if not speaker_turns:
        return []

    merged_turns = []
    prev_turn, _, prev_speaker = speaker_turns[0]
    for turn, _, speaker in speaker_turns[1:]:
        gap = float(turn.start) - float(prev_turn.end)
        if speaker == prev_speaker and gap <= max_gap_s:
            prev_turn = Segment(prev_turn.start, max(prev_turn.end, turn.end))
        else:
            merged_turns.append((prev_turn, prev_speaker))
            prev_turn, prev_speaker = turn, speaker
    merged_turns.append((prev_turn, prev_speaker))
    return sorted(merged_turns, key=lambda item: (float(item[0].start), float(item[0].end)))


def _speaker_label_to_name(speaker_id: str) -> str:
    suffix = speaker_id.split("_")[-1]
    index = int(suffix) if suffix.isdigit() else 0
    return chr(ord("A") + index)


KANJI_DIGITS = "〇一二三四五六七八九"
KANJI_SMALL_UNITS = [(1000, "千"), (100, "百"), (10, "十")]
KANJI_LARGE_UNITS = [(10**12, "兆"), (10**8, "億"), (10**4, "万")]
# 3桁区切りのカンマを含む整数、または小数（全角数字は事前に半角へ寄せる）
NUMBER_PATTERN = re.compile(NUMBER_TEXT)


def _integer_below_10000_to_kanji(value: int) -> str:
    text = ""
    for unit, unit_char in KANJI_SMALL_UNITS:
        digit, value = divmod(value, unit)
        if digit:
            text += ("" if digit == 1 else KANJI_DIGITS[digit]) + unit_char
    return text + (KANJI_DIGITS[value] if value else "")


def _integer_to_kanji(digits: str) -> str:
    # 先頭が0の数字列（007 など）や16桁を超える数字列は、位取りせず1桁ずつ読む
    if (len(digits) > 1 and digits.startswith("0")) or len(digits) > 16:
        return "".join(KANJI_DIGITS[int(digit)] for digit in digits)
    value = int(digits)
    if value == 0:
        return KANJI_DIGITS[0]
    text = ""
    for unit, unit_char in KANJI_LARGE_UNITS:
        chunk, value = divmod(value, unit)
        if chunk:
            text += _integer_below_10000_to_kanji(chunk) + unit_char
    return text + _integer_below_10000_to_kanji(value)


def arabic_numerals_to_kanji(text: str) -> str:
    """算用数字を漢数字に置き換える（50 → 五十、1,000 → 千、3.5 → 三点五）。"""
    text = _to_halfwidth_digits(text)

    def replace(match: re.Match) -> str:
        integer_part, _, fraction_part = match.group(0).replace(",", "").partition(".")
        kanji = _integer_to_kanji(integer_part)
        if fraction_part:
            kanji += "点" + "".join(KANJI_DIGITS[int(digit)] for digit in fraction_part)
        return kanji

    return NUMBER_PATTERN.sub(replace, text)


def _to_halfwidth_digits(text: str) -> str:
    return "".join(chr(ord(char) - 0xFEE0) if "０" <= char <= "９" else char for char in text)


def _replace_tildes(text: str) -> str:
    # 仮名の後の波線は引き延ばし（あの〜 → あのー）、それ以外は範囲（東京〜大阪 → 東京から大阪）、先頭は削除
    characters = []
    for index, char in enumerate(text):
        if char not in TILDES:
            characters.append(char)
        elif characters and KANA_PATTERN.fullmatch(characters[-1]) or characters and characters[-1] == "ー":
            characters.append("ー")
        elif characters:
            characters.append("から")
    return "".join(characters)


def normalize_ipu_text(text: str) -> str:
    """Whisper の書き起こしを、形態素解析と音素アラインメントで扱える文字列にそろえる。"""
    text = _to_halfwidth_digits(text.strip())
    # 数字と組になる記号は、数字を漢数字にする前に読みへ置き換える
    text = CURRENCY_PATTERN.sub(lambda match: match.group(2) + CURRENCY_PREFIXES[match.group(1)], text)
    text = TIME_PATTERN.sub(
        lambda match: f"{match.group(1)}時" + ("" if match.group(2) == "00" else f"{match.group(2)}分"), text
    )
    text = RATIO_PATTERN.sub("対", text)
    text = RANGE_PATTERN.sub(lambda match: f"{match.group(1)}から", text)
    text = UNIT_PATTERN.sub(lambda match: match.group(1) + UNIT_READINGS[match.group(2)], text)
    # 数字は記号の削除より前に漢数字にする（3.5 の小数点や 1,000 のカンマを読みとして残すため）
    text = arabic_numerals_to_kanji(text)
    for symbol, reading in SPOKEN_SYMBOLS.items():
        text = text.replace(symbol, reading)
    text = _replace_tildes(text)
    # 伸ばし棒以外の記号・句読点・空白・制御文字（文字化けの U+FFFD を含む）は削除する
    text = "".join(
        char
        for char in text
        if char in KEPT_SYMBOLS or unicodedata.category(char)[0] not in {"P", "S", "Z", "C"}
    )
    # 先頭の伸ばし棒は伸ばす対象がないので削除する
    return text.lstrip("ー")


def normalize_ipu_table(df_ipu: pd.DataFrame, min_ipu_ms: int = DEFAULT_MIN_IPU_MS) -> pd.DataFrame:
    """IPU.csv の書き起こしを正規化し、正規化後に空になった IPU と min_ipu_ms 未満の IPU を除く。"""
    df = df_ipu.copy()
    df["IPU"] = df["IPU"].fillna("").astype(str).map(normalize_ipu_text)
    long_enough = (df["endTime"] - df["startTime"]) >= max(min_ipu_ms, 0) / 1000.0
    return df[(df["IPU"] != "") & long_enough].reset_index(drop=True)


def _resolve_whisper_device(device: str) -> str:
    """Map unsupported Torch devices to faster-whisper compatible devices."""
    if device == "mps":
        return "cpu"
    return device


def _prepare_runtime_device(device: str | None, device_index: int | None) -> tuple[str, int | None]:
    paths = get_app_paths()
    runtime_device = device or paths.device
    if runtime_device == "mps":
        return ("mps" if detect_device() == "mps" else "cpu"), None
    if runtime_device != "cuda":
        return runtime_device, None

    if detect_device() != "cuda":
        return "cpu", None

    import torch

    device_count = torch.cuda.device_count()
    index = 0 if device_index is None else int(device_index)
    if index < 0 or index >= device_count:
        return "cpu", None

    torch.cuda.set_device(index)
    torch.empty(1, device=f"cuda:{index}")
    return "cuda", index


def _detect_non_silent_chunks(
    audio_segment: np.ndarray,
    sample_rate: int,
    absolute_start: float,
    min_silence_s: float = DEFAULT_PAUSE_THRESHOLD_MS / 1000.0,
    silence_threshold_db: float = SILENCE_THRESHOLD_DB,
) -> list[tuple[float, float]]:
    if audio_segment.size == 0:
        return []

    audio = audio_segment.astype("float32", copy=False)
    peak = float(np.max(np.abs(audio)))
    if peak <= 1e-6:
        return []

    frame_length = max(int(0.02 * sample_rate), 1)
    hop_length = max(int(0.01 * sample_rate), 1)
    threshold = peak * (10 ** (-silence_threshold_db / 20.0))

    speech_frames = []
    for start_sample in range(0, len(audio), hop_length):
        end_sample = min(start_sample + frame_length, len(audio))
        frame = audio[start_sample:end_sample]
        if frame.size == 0:
            continue
        rms = float(np.sqrt(np.mean(frame * frame)))
        if rms > threshold:
            speech_frames.append((start_sample, end_sample))

    if not speech_frames:
        return [(absolute_start, absolute_start + len(audio) / sample_rate)]

    intervals = []
    current_start, current_end = speech_frames[0]
    min_silence_samples = int(min_silence_s * sample_rate)
    min_speech_samples = int(MIN_SPEECH_CHUNK_S * sample_rate)

    for start_sample, end_sample in speech_frames[1:]:
        if start_sample - current_end < min_silence_samples:
            current_end = max(current_end, end_sample)
        else:
            if current_end - current_start >= min_speech_samples:
                intervals.append((current_start, current_end))
            current_start, current_end = start_sample, end_sample

    if current_end - current_start >= min_speech_samples:
        intervals.append((current_start, current_end))

    if not intervals:
        return [(absolute_start, absolute_start + len(audio) / sample_rate)]

    return [
        (
            absolute_start + start_sample / sample_rate,
            absolute_start + min(end_sample, len(audio)) / sample_rate,
        )
        for start_sample, end_sample in intervals
    ]


def _merge_speech_chunks(
    speech_chunks: list[dict[str, float | str]],
    max_gap_s: float,
) -> list[dict[str, float | str]]:
    """近い区間をつなぐ。別話者とは重なってよいので、話者ごとにつないでから時刻順に並べる。"""
    sorted_chunks = sorted(
        speech_chunks,
        key=lambda item: (str(item["speaker"]), float(item["start"]), float(item["end"])),
    )
    if not sorted_chunks:
        return []

    merged = [dict(sorted_chunks[0])]
    for chunk in sorted_chunks[1:]:
        previous = merged[-1]
        gap = float(chunk["start"]) - float(previous["end"])
        if chunk["speaker"] == previous["speaker"] and gap <= max_gap_s:
            previous["end"] = max(float(previous["end"]), float(chunk["end"]))
        else:
            merged.append(dict(chunk))
    return sorted(merged, key=lambda item: (float(item["start"]), float(item["end"])))


# 別話者の発話に入っていると見なす、はみ出しの許容（話者区間の境目は多少ぶれるため）
COVERED_MARGIN_S = 0.05


def is_covered_by_another_speaker(
    chunk: dict[str, float | str],
    speech_chunks: list[dict[str, float | str]],
) -> bool:
    """この区間が、別の話者のもっと長い区間にすっぽり入っているか。

    入っていれば相手の声にかぶられていて文字を取り出せない。頭や末尾が少し重なるだけなら入っていないと見なす。
    """
    start, end = float(chunk["start"]), float(chunk["end"])
    for other in speech_chunks:
        if other is chunk or other["speaker"] == chunk["speaker"]:
            continue
        other_start, other_end = float(other["start"]), float(other["end"])
        if other_end - other_start <= end - start:
            continue
        if other_start <= start + COVERED_MARGIN_S and end - COVERED_MARGIN_S <= other_end:
            return True
    return False


def whisper_initial_prompt(context: str = "") -> str:
    """Whisper に渡す書き出しの指示。文脈（話題・固有名詞など）があれば、フィラーの例の前に付ける。"""
    context = (context or "").strip()
    return f"{context}\n{DEFAULT_FILLER_PROMPT}" if context else DEFAULT_FILLER_PROMPT


def _transcribe_segment_text(
    model: WhisperModel,
    tmp_path: str,
    beam_size: int,
    language: str,
    context: str = "",
) -> str:
    segments, _ = model.transcribe(
        tmp_path,
        beam_size=beam_size,
        word_timestamps=False,
        language=language,
        initial_prompt=whisper_initial_prompt(context),
    )
    return "".join(segment.text.strip() for segment in segments if segment.text).strip()


def is_qwen_asr_model(model_name: str) -> bool:
    return model_name in QWEN_ASR_MODELS


def resolve_custom_asr_model(model_name: str) -> CustomAsrModel | None:
    """利用者のモデルならその設定を返す。組み込みのモデルや Whisper のモデル名なら None。

    どれにも当てはまらない名前は ValueError にする（tranosuke.yaml の書き間違いで読めなかったときに理由を示すため）。
    """
    if model_name in QWEN_ASR_MODELS:
        return None
    errors: list[str] = []
    custom = find_custom_asr_models(errors).get(model_name)
    if custom is not None:
        return custom
    from faster_whisper import available_models

    # Whisper は組み込みの名前のほか、Hugging Face のリポジトリ名や手元のフォルダも受け付ける
    if model_name in available_models() or "/" in model_name or Path(model_name).expanduser().exists():
        return None
    message = f"書き起こしモデル {model_name} が見つかりません。"
    if errors:
        message += "\n読み込めなかった自分のモデル:\n" + "\n".join(f"- {error}" for error in errors)
    raise ValueError(message)


def _load_qwen_asr_model(
    model_name: str, device: str, device_index: int | None, custom: CustomAsrModel | None = None
):
    import torch
    from huggingface_hub import snapshot_download
    from qwen_asr import Qwen3ASRModel

    if custom is not None:
        model_path = custom.path
    else:
        repo_id, subfolder = QWEN_ASR_MODELS[model_name]
        model_path = Path(snapshot_download(repo_id, allow_patterns=[f"{subfolder}/*"])) / subfolder
    if device == "cuda":
        device_map, dtype = f"cuda:{device_index or 0}", torch.bfloat16
    elif device == "mps":
        # MPS では bfloat16 より float16 の方が速い（M 系 Mac で約 2 割）
        device_map, dtype = "mps", torch.float16
    else:
        device_map, dtype = "cpu", torch.float32
    return Qwen3ASRModel.from_pretrained(
        str(model_path),
        dtype=dtype,
        device_map=device_map,
        max_inference_batch_size=QWEN_ASR_BATCH_SIZE,
        max_new_tokens=custom.max_new_tokens if custom is not None else QWEN_ASR_MAX_NEW_TOKENS,
    )


def clean_ruby_asr_text(text: str) -> str:
    # Ruby-ASR は漢字の後ろにふりがなを 漢字[かな] の形で付けることがあるので外す
    return FURIGANA_PATTERN.sub("", text)


def _transcribe_qwen_asr_batch(
    model,
    audios: list[np.ndarray],
    sample_rate: int,
    language: str,
    clean: Callable[[str], str] = clean_ruby_asr_text,
    context: str = "",
) -> list[str]:
    # context（話題・固有名詞など）は、Qwen3-ASR の system の発言として渡される
    results = model.transcribe(
        audio=[(audio.astype("float32", copy=False), sample_rate) for audio in audios],
        context=(context or "").strip(),
        language=QWEN_ASR_LANGUAGES.get(language, language),
    )
    return [clean(result.text) for result in results]


def _warn_leftover_tags(texts: list[str], custom: CustomAsrModel) -> None:
    """後処理のあとに括弧などが残っていたら知らせる（後段ではタグの文字だけが残ってしまうため）。"""
    leftovers = [text for text in texts if LEFTOVER_TAG_PATTERN.search(text)]
    if leftovers:
        examples = " / ".join(leftovers[:3])
        print(
            f"注意: {custom.name} の書き起こしのうち {len(leftovers)} 件に、後処理で消えなかった括弧などが残っています"
            f"（例: {examples}）。{custom.path / CUSTOM_MODEL_FILE} の postprocess を見直してください。",
            file=sys.stderr,
        )


def _is_cuda_device_ordinal_error(error: RuntimeError) -> bool:
    message = str(error)
    return "cudaErrorInvalidDevice" in message or "invalid device ordinal" in message


def _report_progress(progress_callback: ProgressCallback | None, value: float, message: str) -> None:
    if progress_callback is None:
        return
    progress_callback(max(0.0, min(1.0, value)), message)


@dataclass
class TranscriptionModels:
    """書き起こしに使うモデル一式。1 人 1 マイクの録音でチャンネルごとに書き起こすとき、読み込みを 1 回で済ませる。"""

    model_name: str
    custom_model: CustomAsrModel | None
    runtime_device: str
    device_index: int | None
    use_qwen_asr: bool
    whisper_device: str
    whisper_model_name: str
    model: object
    pipeline: object


def load_transcription_models(
    model_name: str = DEFAULT_MODEL_NAME, device: str | None = None, device_index: int | None = None
) -> TranscriptionModels:
    """書き起こしのモデルと話者分離のパイプラインを読み込む。"""
    custom_model = resolve_custom_asr_model(model_name)
    runtime_device, device_index = _prepare_runtime_device(device, device_index)
    use_qwen_asr = is_qwen_asr_model(model_name) or (
        custom_model is not None and custom_model.backend == "qwen3-asr"
    )
    whisper_device = _resolve_whisper_device(runtime_device)
    # 利用者の Whisper モデルは、faster-whisper（CTranslate2）形式のフォルダを読む
    whisper_model_name = str(custom_model.path) if custom_model is not None else model_name
    if use_qwen_asr:
        model = _load_qwen_asr_model(model_name, runtime_device, device_index, custom_model)
    else:
        whisper_kwargs = {"device": whisper_device}
        if whisper_device == "cuda" and device_index is not None:
            whisper_kwargs["device_index"] = device_index
        model = WhisperModel(whisper_model_name, **whisper_kwargs)
    pipeline = load_diarization_pipeline(runtime_device, device_index)
    return TranscriptionModels(
        model_name=model_name,
        custom_model=custom_model,
        runtime_device=runtime_device,
        device_index=device_index,
        use_qwen_asr=use_qwen_asr,
        whisper_device=whisper_device,
        whisper_model_name=whisper_model_name,
        model=model,
        pipeline=pipeline,
    )


def transcribe_ipus(
    audio_path: str | Path,
    model_name: str = DEFAULT_MODEL_NAME,
    pause_threshold_ms: int = DEFAULT_PAUSE_THRESHOLD_MS,
    beam_size: int | None = None,
    language: str = "ja",
    device: str | None = None,
    device_index: int | None = None,
    segment_buffer_s: float = 0.1,
    progress_callback: ProgressCallback | None = None,
    min_ipu_ms: int = DEFAULT_MIN_IPU_MS,
    single_speaker: bool = False,
    num_speakers: int | None = None,
    models: TranscriptionModels | None = None,
    context: str = "",
) -> pd.DataFrame:
    """
    Perform diarization and whisper transcription, then group words into IPUs.

    models に読み込み済みのモデル（load_transcription_models）を渡すと、それを使う（model_name・device は無視する）。
    """
    source = Path(audio_path).expanduser().resolve()
    # 利用者のモデル（tranosuke.yaml を置いたもの）なら設定を読む。名前が見つからなければここで止める
    custom_model = models.custom_model if models is not None else resolve_custom_asr_model(model_name)
    if beam_size is None:
        beam_size = custom_model.beam_size if custom_model is not None else 5
    if custom_model is not None and custom_model.language:
        language = custom_model.language
    _report_progress(progress_callback, 0.01, "音声を読み込んでいます")
    # torchaudio.load は torchcodec 経由で FFmpeg 共有ライブラリを要求するため soundfile で読む
    audio, sample_rate = sf.read(str(source), dtype="float32", always_2d=True)
    wav = audio.mean(axis=1)
    waveform = torch.from_numpy(wav).unsqueeze(0)

    _report_progress(progress_callback, 0.05, "モデルを準備しています")
    if models is None:
        models = load_transcription_models(model_name, device, device_index)
    model_name = models.model_name
    use_qwen_asr, whisper_device = models.use_qwen_asr, models.whisper_device
    whisper_model_name, model, pipeline = models.whisper_model_name, models.model, models.pipeline
    fallback_cpu_model = None

    _report_progress(progress_callback, 0.12, "話者分離を実行しています")
    with ProgressHook() as hook:
        diarization = diarize(pipeline, waveform, sample_rate, num_speakers=num_speakers, hook=hook)

    ipus = []
    id_digits = timecode_integer_digits(len(wav) / sample_rate)
    pause_threshold_s = max(pause_threshold_ms, 0) / 1000.0
    # 重なり発話も区間として残す（別話者の発話にすっぽり入るものだけ、あとで中身を空にする）
    speaker_turns = diarization.speaker_diarization
    if single_speaker:
        # 話者が1人の音声では、pyannote が別話者として切り出した区間もすべて同じ話者として扱う
        speaker_turns = speaker_turns.rename_labels({label: SINGLE_SPEAKER_LABEL for label in speaker_turns.labels()})
    merged_turns = merge_consecutive_turns(speaker_turns, max_gap_s=pause_threshold_s)
    total_turns = max(len(merged_turns), 1)
    _report_progress(progress_callback, 0.25, f"話者区間を処理しています 0/{len(merged_turns)}")

    speech_chunks = []
    for turn_index, (turn, speaker_id) in enumerate(merged_turns, start=1):
        turn_start = float(turn.start)
        turn_end = float(turn.end)
        # 前後の余白は同じ話者の区間までにとどめる（別話者とは重なってよい）
        previous_turns = [
            other_turn
            for other_turn, other_speaker in merged_turns
            if other_speaker == speaker_id and float(other_turn.end) <= turn_start
        ]
        next_turns = [
            other_turn
            for other_turn, other_speaker in merged_turns
            if other_speaker == speaker_id and float(other_turn.start) >= turn_end
        ]
        previous_end = max((float(other_turn.end) for other_turn in previous_turns), default=0.0)
        next_start = min(
            (float(other_turn.start) for other_turn in next_turns),
            default=len(wav) / sample_rate,
        )
        detection_start = max(turn_start - segment_buffer_s, previous_end, 0.0)
        detection_end = min(turn_end + segment_buffer_s, next_start, len(wav) / sample_rate)
        start_sample = max(int(detection_start * sample_rate), 0)
        end_sample = min(int(detection_end * sample_rate), len(wav))
        detection_audio = wav[start_sample:end_sample]
        speaker = _speaker_label_to_name(speaker_id)

        chunks = _detect_non_silent_chunks(
            detection_audio,
            sample_rate,
            detection_start,
            min_silence_s=pause_threshold_s,
        )
        chunks = [(start, end) for start, end in chunks if end > start]
        for speech_start, speech_end in chunks:
            speech_chunks.append(
                {
                    "speaker": speaker,
                    "speaker_id": speaker_id,
                    "start": speech_start,
                    "end": speech_end,
                }
            )

        _report_progress(
            progress_callback,
            0.25 + 0.20 * (turn_index / total_turns),
            f"無音区間を検出しています {turn_index}/{len(merged_turns)}",
        )

    speech_chunks = _merge_speech_chunks(speech_chunks, pause_threshold_s)
    min_ipu_s = max(min_ipu_ms, 0) / 1000.0
    speech_chunks = [
        chunk for chunk in speech_chunks if float(chunk["end"]) - float(chunk["start"]) >= min_ipu_s
    ]
    for chunk in speech_chunks:
        chunk["covered"] = is_covered_by_another_speaker(chunk, speech_chunks)
    # まず全 IPU の音声を切り出し、そのあとモデルに渡す（Qwen3-ASR はまとめて渡すと速い）
    segments = []
    for chunk in speech_chunks:
        if chunk["covered"]:
            # 相手の声にすっかり埋もれていて文字を取り出せないので、区間だけ残して書き起こさない
            continue
        speech_start = float(chunk["start"])
        speech_end = float(chunk["end"])
        previous_chunks = [
            other_chunk
            for other_chunk in speech_chunks
            if other_chunk["speaker"] == chunk["speaker"]
            and other_chunk is not chunk
            and float(other_chunk["end"]) <= speech_start
        ]
        next_chunks = [
            other_chunk
            for other_chunk in speech_chunks
            if other_chunk["speaker"] == chunk["speaker"]
            and other_chunk is not chunk
            and float(other_chunk["start"]) >= speech_end
        ]
        previous_chunk_end = max(
            (float(other_chunk["end"]) for other_chunk in previous_chunks),
            default=0.0,
        )
        next_chunk_start = min(
            (float(other_chunk["start"]) for other_chunk in next_chunks),
            default=len(wav) / sample_rate,
        )
        transcribe_start = max(speech_start - segment_buffer_s, previous_chunk_end, 0.0)
        transcribe_end = min(speech_end + segment_buffer_s, next_chunk_start, len(wav) / sample_rate)
        chunk_start_sample = max(int(transcribe_start * sample_rate), 0)
        chunk_end_sample = min(int(transcribe_end * sample_rate), len(wav))
        chunk_audio = wav[chunk_start_sample:chunk_end_sample]
        if chunk_audio.size == 0:
            continue
        segments.append((chunk, chunk_audio))

    total_segments = max(len(segments), 1)

    def report_transcription_progress(done: int) -> None:
        _report_progress(
            progress_callback,
            0.45 + 0.53 * (done / total_segments),
            f"書き起こしています {done}/{len(segments)}",
        )

    texts = [""] * len(segments)
    confidence = [(None, None)] * len(segments)
    if use_qwen_asr:
        # 長さの近いものを同じバッチにすると、パディングが減って速くなる
        order = sorted(range(len(segments)), key=lambda index: len(segments[index][1]))
        for batch_start in range(0, len(order), QWEN_ASR_BATCH_SIZE):
            batch = order[batch_start : batch_start + QWEN_ASR_BATCH_SIZE]
            audios = [segments[index][1] for index in batch]
            if is_qwen_asr_model(model_name):
                from tranosuke.confidence import transcribe_ruby

                results = transcribe_ruby(model, audios, sample_rate, QWEN_ASR_LANGUAGES.get(language, language), context)
                for index, (text, score, characters) in zip(batch, results):
                    texts[index] = text
                    confidence[index] = (score, characters)
            else:
                batch_texts = _transcribe_qwen_asr_batch(
                    model, audios, sample_rate, language,
                    clean=custom_model.clean if custom_model is not None else clean_ruby_asr_text,
                    context=context,
                )
                for index, text in zip(batch, batch_texts):
                    texts[index] = text
            report_transcription_progress(batch_start + len(batch))
    else:
        for segment_index, (_, chunk_audio) in enumerate(segments):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_wav_file:
                tmp_path = tmp_wav_file.name

            try:
                sf.write(tmp_path, chunk_audio, sample_rate)
                try:
                    texts[segment_index] = _transcribe_segment_text(model, tmp_path, beam_size, language, context)
                except RuntimeError as error:
                    if whisper_device != "cuda" or not _is_cuda_device_ordinal_error(error):
                        raise
                    if fallback_cpu_model is None:
                        fallback_cpu_model = WhisperModel(whisper_model_name, device="cpu")
                    texts[segment_index] = _transcribe_segment_text(
                        fallback_cpu_model, tmp_path, beam_size, language, context
                    )
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            report_transcription_progress(segment_index + 1)
        if custom_model is not None:
            texts = [custom_model.clean(text) for text in texts]

    if custom_model is not None:
        _warn_leftover_tags(texts, custom_model)
    for (chunk, _), text, (score, characters) in zip(segments, texts, confidence):
        chunk["IPU"] = normalize_ipu_text(text)
        chunk["confidence"] = score
        chunk["char_confidences"] = characters
    for chunk in speech_chunks:
        # 埋もれた区間は中身を空、確からしさを 0 にして、画面で直せるようにしておく
        text = "" if chunk["covered"] else str(chunk.get("IPU") or "")
        if not text and not chunk["covered"]:
            continue
        speaker = str(chunk["speaker"])
        speech_start = float(chunk["start"])
        characters = None if chunk["covered"] else chunk.get("char_confidences")
        ipus.append(
            {
                "filename": source.stem,
                "speaker": speaker,
                "tier": f"IPU_{speaker}",
                "IPUID": f"{float_to_timecode(speech_start, id_digits)}{speaker}",
                "startTime": round(speech_start, 3),
                "endTime": round(float(chunk["end"]), 3),
                "IPU": text,
                "confidence": 0.0 if chunk["covered"] else chunk.get("confidence"),
                "char_confidences": json.dumps(characters) if characters is not None else None,
            }
        )

    _report_progress(progress_callback, 1.0, "IPU書き起こしが完了しました")
    return pd.DataFrame(ipus, columns=IPU_COLUMNS)


IPU_COLUMNS = ["filename", "speaker", "tier", "IPUID", "startTime", "endTime", "IPU", "confidence", "char_confidences"]


def transcribe_recording(
    prepared,
    model_name: str = DEFAULT_MODEL_NAME,
    pause_threshold_ms: int = DEFAULT_PAUSE_THRESHOLD_MS,
    beam_size: int | None = None,
    language: str = "ja",
    device: str | None = None,
    device_index: int | None = None,
    segment_buffer_s: float = 0.1,
    progress_callback: ProgressCallback | None = None,
    min_ipu_ms: int = DEFAULT_MIN_IPU_MS,
    single_speaker: bool = False,
    num_speakers: int | None = None,
    context: str = "",
) -> pd.DataFrame:
    """prepare_recording でそろえた録音を書き起こす。

    1 人 1 マイクなら、話者ごとの音声をそれぞれ 1 人の話者として書き起こし（話者はチャンネル順に A, B, …）、
    時刻順に並べる。そうでなければ、混ぜた音声を話者分離して書き起こす。
    """
    options = dict(
        pause_threshold_ms=pause_threshold_ms,
        beam_size=beam_size,
        language=language,
        segment_buffer_s=segment_buffer_s,
        min_ipu_ms=min_ipu_ms,
        context=context,
    )
    if not prepared.per_speaker:
        return transcribe_ipus(
            prepared.mixed_wav,
            model_name=model_name,
            device=device,
            device_index=device_index,
            progress_callback=progress_callback,
            single_speaker=single_speaker,
            num_speakers=num_speakers,
            **options,
        )

    _report_progress(progress_callback, 0.0, "モデルを準備しています")
    models = load_transcription_models(model_name, device, device_index)
    id_digits = timecode_integer_digits(sf.info(str(prepared.mixed_wav)).duration)
    n_speakers = len(prepared.speaker_wavs)
    frames = []
    for index, (name, wav_path) in enumerate(zip(prepared.speaker_names, prepared.speaker_wavs)):

        def speaker_progress(value: float, message: str, index=index, name=name) -> None:
            _report_progress(progress_callback, (index + value) / n_speakers, f"話者 {name}: {message}")

        df = transcribe_ipus(wav_path, single_speaker=True, models=models, progress_callback=speaker_progress, **options)
        if df.empty:
            continue
        df["filename"] = prepared.mixed_wav.stem
        df["speaker"] = name
        df["tier"] = f"IPU_{name}"
        df["IPUID"] = [f"{float_to_timecode(float(start), id_digits)}{name}" for start in df["startTime"]]
        frames.append(df.reindex(columns=IPU_COLUMNS))
    if not frames:
        return pd.DataFrame(columns=IPU_COLUMNS)
    return pd.concat(frames).sort_values(["startTime", "speaker"]).reset_index(drop=True)


def transcribe_media_to_ipu_csv(
    input_path: str | Path | list[str | Path],
    output_dir: str | Path | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
    beam_size: int | None = None,
    pause_threshold_ms: int = DEFAULT_PAUSE_THRESHOLD_MS,
    device: str | None = None,
    device_index: int | None = None,
    segment_buffer_s: float = 0.1,
    progress_callback: ProgressCallback | None = None,
    min_ipu_ms: int = DEFAULT_MIN_IPU_MS,
    single_speaker: bool = False,
    num_speakers: int | None = None,
    normalize_volume: bool = False,
    recording_mode: str = "auto",
    remove_bleed: bool = True,
    context: str = "",
) -> tuple[Path, pd.DataFrame]:
    """
    Convert media to wav if needed, transcribe it, and save IPU.csv.

    input_path は 1 つのファイル、または話者ごとのファイルのリスト。recording_mode は録り方
    （tranosuke.recording.RECORDING_MODES）。1 人 1 マイクなら、remove_bleed で回り込みを取り除いてから書き起こす。
    """
    from tranosuke.recording import prepare_recording

    def prepare_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, 0.1 * value, message)

    prepared = prepare_recording(
        input_path,
        mode=recording_mode,
        output_dir=output_dir,
        remove_bleed=remove_bleed,
        normalize_volume=normalize_volume,
        progress_callback=prepare_progress,
    )

    def transcribe_progress(value: float, message: str) -> None:
        _report_progress(progress_callback, 0.1 + 0.85 * value, message)

    df_ipu = transcribe_recording(
        prepared,
        model_name=model_name,
        beam_size=beam_size,
        pause_threshold_ms=pause_threshold_ms,
        device=device,
        device_index=device_index,
        segment_buffer_s=segment_buffer_s,
        progress_callback=transcribe_progress,
        min_ipu_ms=min_ipu_ms,
        single_speaker=single_speaker,
        num_speakers=num_speakers,
        context=context,
    )
    csv_path = prepared.output_dir / "IPU.csv"
    _report_progress(progress_callback, 0.98, "CSVへ保存しています")
    df_ipu.to_csv(csv_path, encoding="utf-8_sig", index=False)
    if not df_ipu.empty:
        from tranosuke.export import export_annotations

        # ELAN・Praat で書き起こしを確かめたり直したりできるように、IPU の層だけでも書き出しておく
        export_annotations(prepared.output_dir)
    _report_progress(progress_callback, 1.0, "IPU書き起こしCSVを保存しました")
    return csv_path, df_ipu


# GUI で選べる書き起こしのモデル（表示名 → 設定）
QUALITY_OPTIONS = {
    "Ruby-ASR 字幕向け（subtitle）": {"model_name": "ruby-subtitle", "beam_size": 5},
    "Ruby-ASR 逐語向け（verbatim）": {"model_name": "ruby-verbatim", "beam_size": 5},
    "Whisper turbo（スピード優先）": {"model_name": "turbo", "beam_size": 5},
    "Whisper large-v3（クオリティ優先）": {"model_name": "large-v3", "beam_size": 10},
}


def quality_options(errors: list[str] | None = None) -> dict[str, dict]:
    """組み込みのモデルに、自分のモデル（models/ などに tranosuke.yaml を置いたもの）を加える。"""
    options = dict(QUALITY_OPTIONS)
    for model in find_custom_asr_models(errors).values():
        options[f"{model.label}（自分のモデル: {model.name}）"] = {"model_name": model.name, "beam_size": model.beam_size}
    return options
