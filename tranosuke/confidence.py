"""Ruby-ASR の生成確率と、正規化後の文字への対応。"""

from difflib import SequenceMatcher
import math

COLUMNS = ["confidence", "char_confidences"]

# Qwen の ByteLevel tokenizer が各バイトに割り当てる文字。
_VISIBLE = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
_HIDDEN = iter(range(256, 512))
_BYTE_MAP = {chr(b if b in _VISIBLE else next(_HIDDEN)): b for b in range(256)}


def character_confidences(tokenizer, ids, probabilities, raw, normalized):
    """同じ文字に対応するトークンが複数あれば、最小確率を使う。"""
    from tranosuke.transcription import FURIGANA_PATTERN

    probabilities_by_byte = []
    decoded = bytearray()
    for token, probability in zip(tokenizer.convert_ids_to_tokens(ids), probabilities):
        try:
            encoded = bytes(_BYTE_MAP[c] for c in token)
        except KeyError:
            return None
        decoded.extend(encoded)
        probabilities_by_byte.extend([probability] * len(encoded))
    if decoded != raw.encode("utf-8"):
        return None
    removed = {i for match in FURIGANA_PATTERN.finditer(raw) for i in range(*match.span())}
    letters, scores = [], []
    offset = 0
    for i, character in enumerate(raw):
        end = offset + len(character.encode("utf-8"))
        if i not in removed:
            letters.append(character)
            scores.append(min(probabilities_by_byte[offset:end]))
        offset = end
    result = [None] * len(normalized)
    for i, j, size in SequenceMatcher(None, "".join(letters), normalized, autojunk=False).get_matching_blocks():
        result[j:j + size] = scores[i:i + size]
    return result


def transcribe_ruby(model, audios, sample_rate, language, context):
    import torch
    from qwen_asr.inference.utils import (
        MAX_ASR_INPUT_SECONDS, SAMPLE_RATE, normalize_audios, normalize_language_name, parse_asr_output,
        split_audio_into_chunks, validate_language,
    )
    from transformers import LogitsProcessor

    from tranosuke.transcription import clean_ruby_asr_text, normalize_ipu_text

    class GreedyProbabilities(LogitsProcessor):
        def __init__(self):
            self.steps = []

        def __call__(self, input_ids, scores):
            logits = scores.float()
            self.steps.append(logits.amax(dim=-1) - logits.logsumexp(dim=-1))
            return scores

    if language and language.strip():
        language = normalize_language_name(language)
        validate_language(language)
    else:
        language = None
    waveforms = normalize_audios([(audio, sample_rate) for audio in audios])
    parts = [(i, chunk) for i, wav in enumerate(waveforms)
             for chunk, _ in split_audio_into_chunks(wav, SAMPLE_RATE, MAX_ASR_INPUT_SECONDS)]
    prompt = model._build_text_prompt(context=(context or "").strip(), force_language=language)
    tokenizer = model.processor.tokenizer
    eos_ids = [151645, 151643]  # Qwen3ASRForConditionalGeneration.generate の既定値
    results = [[] for _ in audios]
    batch_size = model.max_inference_batch_size or len(parts) or 1
    if batch_size < 0:
        batch_size = len(parts) or 1
    with torch.inference_mode():
        for first in range(0, len(parts), batch_size):
            batch = parts[first:first + batch_size]
            inputs = model.processor(text=[prompt] * len(batch), audio=[audio for _, audio in batch],
                                     return_tensors="pt", padding=True)
            inputs = inputs.to(model.model.device).to(model.model.dtype)
            capture = GreedyProbabilities()
            output = model.model.generate(**inputs, max_new_tokens=model.max_new_tokens, eos_token_id=eos_ids,
                                          do_sample=False, num_beams=1, logits_processor=[capture])
            generated = output.sequences[:, inputs["input_ids"].shape[1]:].tolist()
            probabilities = torch.stack(capture.steps, dim=1).exp().tolist()
            raw_texts = tokenizer.batch_decode(generated, skip_special_tokens=True,
                                               clean_up_tokenization_spaces=False)
            for (i, _), ids, probs, raw in zip(batch, generated, probabilities, raw_texts):
                end = next((j for j, token in enumerate(ids) if token in eos_ids), len(ids))
                _, parsed = parse_asr_output(raw, user_language=language)
                results[i].append((ids[:end], probs[:end], raw, parsed))

    scored = []
    for chunks in results:
        text = clean_ruby_asr_text("".join(part[3] for part in chunks))
        normalized = normalize_ipu_text(text)
        probabilities = [p for _, scores, _, _ in chunks for p in scores if math.isfinite(p)]
        characters = None
        if len(chunks) == 1:
            ids, scores, raw, parsed = chunks[0]
            if parsed == raw.strip() and all(math.isfinite(p) for p in scores):
                characters = character_confidences(tokenizer, ids, scores, raw, normalized)
        scored.append((text, min(probabilities, default=None), characters))
    return scored
