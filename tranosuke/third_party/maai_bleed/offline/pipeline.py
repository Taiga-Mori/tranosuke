# このファイルは MaAI（https://github.com/MaAI-Kyoto/MaAI、MIT License、
# Copyright (c) 2025 MaAI Development Team）の src/maai/bleed/offline/pipeline.py を取り込んだもの。
# MaAI の commit ec88ff4 の版に、話者3人以上に対応させる変更と、オフラインのウォームスタート（先頭 60 秒で学習し、学習し終えた状態で先頭から処理し直す）を加えている（とらのすけの作者による）。
# ライセンスの全文は、とらのすけの THIRD_PARTY_NOTICES.md にある。
"""Offline bleed removal for one recorded session (N lapel mics, N >= 2).

    mic 1 --+
    mic 2 --+- delay estimation -> reference alignment -> multi-reference linear AEC (PBFDAF)
    mic 3 --+     -> residual suppression -> mic i cleaned
Every mic is processed the same way, with all the other mics as its references.
"""
import json
import os
import time
import warnings

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfiltfilt

from .aes2 import residual_echo_suppress_v2
from .delay import align_reference, estimate_delay
from .pbfdaf import pbfdaf

DEFAULTS = dict(
    sr=16000,
    hpf_hz=60.0,
    margin=32,           # how many samples the reference leads the bleed
    block=256,
    n_part=12,           # filter length = block * n_part (192 ms at 16 kHz)
    mu_max=0.5,
    adapt_mode="far_single",
    near_hold_ms=300.0,  # freeze adaptation after near-end speech
    dtd_ratio_db=6.0,
    passes=2,
    drift_threshold=2.0,
    min_delay_ms=0.0,    # lower end of the delay search window (bleed is never an advance;
                         # raise above 0, or lower, only if the channels have a device offset)
    delay_tol_ms=1.0,    # how far the two directions of a pair may disagree before one is rejected
    aes=True,            # False: linear AEC only (least distortion)
    aes_t60=0.3,
    aes_pow_path=True,   # use the power-domain bleed path model for the residual estimate
    aes_beta=0.7,        # residual suppression strength
    aes_floor_db=-25.0,  # band gain floor during near-end speech
    aes_absent_db=-30.0,  # extra suppression while the near-end talker is silent
    aes_dd_alpha=0.6,    # decision-directed smoothing
    aes_near_thr_db=3.0,  # near-end speech decision threshold
    aes_pre_ms=60.0,     # look-ahead of the near-end speech mask
    aes_post_ms=250.0,   # hangover of the near-end speech mask
    aes_n_bands=48,      # number of ERB bands for the gain
    aes_cng=1.0,         # comfort noise level (0 disables, 1 = input background level)
    aes_refine=1,        # times to re-run AES with the partners' AES outputs as the references
    aes_res_cap=True,    # cap the residual estimate at the observed power (prevents over-suppression
                         # of the near-end talker during double talk)
    warm_sec=60.0,       # offline warm start: learn on the first warm_sec seconds, then process from the
                         # start with what was learned (0 disables; the whole recording if it is shorter)
)


def preprocess(x, sr_in, sr, hpf_hz):
    if sr_in != sr:
        g = np.gcd(int(sr_in), int(sr))
        x = resample_poly(x, sr // g, sr_in // g)
    if hpf_hz:
        x = sosfiltfilt(butter(2, hpf_hz, "highpass", fs=sr, output="sos"), x)
    return x


def _align_all(sources, length, delays, drifts, p):
    """Align every partner reference of one mic (``sources``/``delays``/``drifts`` are parallel)."""
    return [align_reference(s, length, dl, p["margin"], dr, p["drift_threshold"])
            for s, dl, dr in zip(sources, delays, drifts)]


def _repair_delays(d, N, sr, tol_ms):
    """Make the pairwise bleed delays physically consistent.

    The bleed of j into i and of i into j travel the same path -- partner distance minus the short
    hop from each mouth to its own lapel -- so d[i][j] and d[j][i] must agree. Where they do not,
    one of the two GCC-PHAT peaks is spurious (it happens when a pair has few frames in which the
    reference dominates both other mics); we keep the direction with the better-supported peak and
    mirror it. A pair with no usable estimate at all falls back to the session median, since the
    talkers sit at roughly equal distances.
    """
    tol = tol_ms * 1e-3 * sr
    pairs = [(i, j) for i in range(N) for j in range(i + 1, N)]
    repairs = []
    support = lambda e: (e["n_inliers"], e["strength"])
    for i, j in pairs:
        a, b = d[i][j], d[j][i]
        ok_a, ok_b = a["n_blocks"] > 0, b["n_blocks"] > 0
        if ok_a and ok_b and abs(a["bulk_delay"] - b["bulk_delay"]) <= tol:
            continue
        if ok_a or ok_b:
            keep, drop = (a, b) if (not ok_b or (ok_a and support(a) >= support(b))) else (b, a)
            repairs.append(dict(pair=f"{i + 1}-{j + 1}", reason="directions disagree" if ok_a and ok_b
                                else "one direction unusable",
                                was=[a["bulk_delay"], b["bulk_delay"]], now=keep["bulk_delay"]))
            drop["bulk_delay"] = keep["bulk_delay"]
            drop["repaired"] = True
        else:
            repairs.append(dict(pair=f"{i + 1}-{j + 1}", reason="no usable estimate",
                                was=[a["bulk_delay"], b["bulk_delay"]], now=None))
            a["repaired"] = b["repaired"] = True
            a["bulk_delay"] = b["bulk_delay"] = None
    known = [d[i][j]["bulk_delay"] for i, j in pairs if d[i][j]["bulk_delay"] is not None]
    fallback = float(np.median(known)) if known else 0.0
    for i, j in pairs:
        if d[i][j]["bulk_delay"] is None:
            d[i][j]["bulk_delay"] = d[j][i]["bulk_delay"] = fallback
            for r in repairs:
                if r["pair"] == f"{i + 1}-{j + 1}" and r["now"] is None:
                    r["now"] = fallback
    return repairs


def linear_stage(mic, refs_al, p, log):
    """Linear AEC against the already aligned references. Returns the pbfdaf result dict."""
    t0 = time.time()
    kw = dict(block=p["block"], n_part=p["n_part"], mu_max=p["mu_max"], dtd_ratio_db=p["dtd_ratio_db"],
              adapt_mode=p["adapt_mode"], near_hold_ms=p["near_hold_ms"], sr=p["sr"])
    # Offline warm start: a filter that starts from zero needs a while to converge, which left bleed
    # in the first minute. Learn on the first warm_sec seconds, then process the whole recording from
    # the start with the learned state. Learning on the whole recording instead gave the same result
    # at 1.5 times the cost (CEJC, 5 conversations). If the filter did not converge in that time
    # (too little far-end-only speech), start from zero as before.
    init = None
    n = int(p["warm_sec"] * p["sr"])
    if n > 0:
        pre = pbfdaf(mic[:n], [r[:n] for r in refs_al], **kw)
        log["warm_adapted"] = bool(pre["stats"]["adapted"])
        init = pre["state"] if pre["stats"]["adapted"] else None
    res = pbfdaf(mic, refs_al, init_state=init, **kw)
    log["aec"] = res["stats"]
    log["aec_sec"] = round(time.time() - t0, 1)
    return res


def aes_stage(mic, res, refs_al, p, log):
    """Residual suppression. Returns (output, output without comfort noise)."""
    if not p["aes"]:
        return res["e"], res["e"]
    t0 = time.time()
    ak = dict(sr=p["sr"], beta=p["aes_beta"], floor_db=p["aes_floor_db"],
              t60=p["aes_t60"], dtd_ratio_db=p["dtd_ratio_db"], near_hold_ms=p["near_hold_ms"],
              use_pow_path=p["aes_pow_path"], dd_alpha=p["aes_dd_alpha"], absent_db=p["aes_absent_db"],
              near_thr_db=p["aes_near_thr_db"], pre_ms=p["aes_pre_ms"], post_ms=p["aes_post_ms"],
              cng=p["aes_cng"], n_bands=p["aes_n_bands"], res_cap=p["aes_res_cap"])
    # Offline warm start (see linear_stage): learn the residual bleed model on the first warm_sec seconds.
    model = None
    n = int(p["warm_sec"] * p["sr"])
    if n > 0:
        model = residual_echo_suppress_v2(res["e"][:n], res["y"][:n], mic[:n], [r[:n] for r in refs_al],
                                          learn_only_model=True, **ak)
    out, st, clean = residual_echo_suppress_v2(res["e"], res["y"], mic, refs_al, return_clean=True,
                                               init_model=model, **ak)
    log["aes"] = st
    log["aes_sec"] = round(time.time() - t0, 1)
    return out, clean


def process_session(mics, sr_in, **kw):
    """Remove the mutual bleed between N synchronized lapel-mic recordings.

    Args:
        mics (Sequence[np.ndarray] | np.ndarray): The mono signal of each speaker's mic (same clock
            and start), or a 2-D array of shape (n_samples, n_mics).
        sr_in (int): Sample rate of the inputs.
        **kw: Overrides of :data:`DEFAULTS`.

    Returns:
        tuple: (outputs, log). ``outputs`` is a list of float32 arrays at ``sr`` (16 kHz by default),
        one per input mic.
    """
    unknown = set(kw) - set(DEFAULTS)
    if unknown:
        raise TypeError(f"Unknown bleed removal parameter(s): {sorted(unknown)}")
    p = dict(DEFAULTS, **kw)
    sr = p["sr"]
    if isinstance(mics, np.ndarray) and mics.ndim == 2:
        mics = [mics[:, i] for i in range(mics.shape[1])]
    N = len(mics)
    if N < 2:
        raise ValueError(f"At least 2 mics are needed, got {N}")
    x = [preprocess(np.asarray(m, np.float64), sr_in, sr, p["hpf_hz"]) for m in mics]
    n = min(len(m) for m in x)
    x = [m[:n] for m in x]

    # peak normalization (as in Seamless Interaction); the original scale is restored at the end
    peaks = [float(np.max(np.abs(m)) + 1e-12) for m in x]
    x = [m / g for m, g in zip(x, peaks)]

    # Delay estimation for every ordered pair. d[i][j] = delay of mic j's voice bleeding into mic i.
    # Half the difference of the two directions' slopes = clock drift (distance changes due to
    # speaker movement have the same sign in both directions).
    d = [[None] * N for _ in range(N)]
    for i in range(N):
        for j in range(N):
            if i != j:
                d[i][j] = estimate_delay(x[i], x[j], sr, ratio_db=p["dtd_ratio_db"],
                                         others=[x[k] for k in range(N) if k not in (i, j)],
                                         min_lag_ms=p["min_delay_ms"])
    repairs = _repair_delays(d, N, sr, p["delay_tol_ms"])
    drift = np.zeros((N, N))
    for i in range(N):
        for j in range(i + 1, N):
            # a repaired pair has at least one bogus slope, so claim no clock drift for it rather
            # than resampling the reference by a made-up amount
            if d[i][j].get("repaired") or d[j][i].get("repaired"):
                continue
            drift[i][j] = (d[i][j]["drift"] - d[j][i]["drift"]) / 2.0
            drift[j][i] = -drift[i][j]
    # per mic: the partner indices and the (bulk delay, drift) of each partner's reference
    partners = [[j for j in range(N) if j != i] for i in range(N)]
    bulk = [[d[i][j]["bulk_delay"] for j in partners[i]] for i in range(N)]
    drifts = [[drift[i][j] for j in partners[i]] for i in range(N)]

    log = dict(params=p, n_mics=N, n_samples=n, peaks=peaks, delay_repairs=repairs,
               clock_drift={f"{i + 1}-{j + 1}": float(drift[i][j]) for i in range(N) for j in range(i + 1, N)},
               delays={f"{j + 1}->{i + 1}": {k: v for k, v in d[i][j].items() if k != "block_delays"}
                       for i in range(N) for j in range(N) if i != j},
               mics=[{} for _ in range(N)])

    # Linear AEC. From the 2nd pass on, the partners' linear AEC outputs are the references (less of
    # our own voice in them). The non-linear AES output is not used for the linear filter.
    src = list(x)
    res, ral = [None] * N, [None] * N
    for it in range(p["passes"]):
        for i in range(N):
            li = log["mics"][i].setdefault(f"pass{it + 1}", {})
            ral[i] = _align_all([src[j] for j in partners[i]], n, bulk[i], drifts[i], p)
            res[i] = linear_stage(x[i], ral[i], p, li)
        src = [res[i]["e"].astype(np.float64) for i in range(N)]

    # Residual suppression
    out, clean = [None] * N, [None] * N
    for i in range(N):
        li = log["mics"][i][f"pass{p['passes']}"]
        out[i], clean[i] = aes_stage(x[i], res[i], ral[i], p, li)
    # aes_refine: re-run AES using the partners' AES outputs (without comfort noise) as the references.
    # Less of our own voice remains in them, so it no longer leaks into the power-domain bleed estimate
    # (the power model ignores phase, so a non-linearly processed reference is fine).
    for it in range(p["aes_refine"]):
        new_clean = [None] * N
        for i in range(N):
            li = log["mics"][i].setdefault(f"refine{it + 1}", {})
            refs_al = _align_all([clean[j].astype(np.float64) for j in partners[i]], n, bulk[i], drifts[i], p)
            out[i], new_clean[i] = aes_stage(x[i], res[i], refs_al, p, li)
        clean = new_clean

    return [(o * g).astype(np.float32) for o, g in zip(out, peaks)], log


def _to_int16(x):
    return np.clip(np.round(x * 32767), -32768, 32767).astype(np.int16)


def process_files(inputs, out_dir=".", prefix=None, **params):
    """Apply offline bleed removal to recorded files and write the results.

    Give either one multichannel WAV (one channel per speaker) or one mono WAV per speaker.
    Writes ``{prefix}_s1.wav`` ... ``{prefix}_sN.wav`` and ``{prefix}_multi.wav`` (16 kHz, PCM16,
    N channels) plus ``{prefix}_bleed_log.json`` into ``out_dir``.

    Args:
        inputs (str | Sequence[str]): One multichannel WAV path, or the mono WAV path of each mic.
        out_dir (str): Output directory.
        prefix (str, optional): Output file prefix (defaults to the first input file name).
        **params: Overrides of :data:`DEFAULTS`.

    Returns:
        dict: Paths of the written files (keys: s1 ... sN, multi, log).
    """
    t0 = time.time()
    if isinstance(inputs, str):
        inputs = [inputs]
    inputs = list(inputs)
    if len(inputs) == 1:
        x, sr_in = sf.read(inputs[0], dtype="float64")
        if x.ndim != 2 or x.shape[1] < 2:
            raise ValueError(f"{inputs[0]}: a single input must have at least 2 channels "
                             f"(one per speaker); give one mono file per speaker otherwise")
        mics = [x[:, i] for i in range(x.shape[1])]
    else:
        mics, sr_in = [], None
        for path in inputs:
            m, sr_m = sf.read(path, dtype="float64")
            if m.ndim > 1:
                m = m[:, 0]
            if sr_in is None:
                sr_in = sr_m
            elif sr_m != sr_in:
                raise ValueError(f"Sample rate mismatch: {inputs[0]} is {sr_in} Hz, {path} is {sr_m} Hz")
            mics.append(m)
        lens = {len(m) for m in mics}
        if len(lens) > 1:
            warnings.warn(f"Length mismatch {sorted(lens)}; truncating to the shortest one")

    outs, log = process_session(mics, sr_in, **params)
    sr = log["params"]["sr"]
    N = len(outs)

    prefix = prefix or os.path.splitext(os.path.basename(inputs[0]))[0]
    os.makedirs(out_dir, exist_ok=True)
    paths = {f"s{i + 1}": os.path.join(out_dir, f"{prefix}_s{i + 1}.wav") for i in range(N)}
    paths["multi"] = os.path.join(out_dir, f"{prefix}_multi.wav")
    paths["log"] = os.path.join(out_dir, f"{prefix}_bleed_log.json")
    ints = [_to_int16(o) for o in outs]
    for i, y in enumerate(ints):
        sf.write(paths[f"s{i + 1}"], y, sr, subtype="PCM_16")
    sf.write(paths["multi"], np.stack(ints, 1), sr, subtype="PCM_16")
    log.update(inputs=inputs, input_sr=sr_in,
               clipped_samples=int(sum(np.sum(np.abs(o) >= 1.0) for o in outs)),
               elapsed_sec=round(time.time() - t0, 1))
    with open(paths["log"], "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1, ensure_ascii=False, default=float)
    return paths
