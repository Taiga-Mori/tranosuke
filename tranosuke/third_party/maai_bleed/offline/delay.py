# このファイルは MaAI（https://github.com/MaAI-Kyoto/MaAI、MIT License、
# Copyright (c) 2025 MaAI Development Team）の src/maai/bleed/offline/delay.py を取り込んだもの。
# MaAI の commit ec88ff4 の版に、話者3人以上に対応させる変更（とらのすけの作者による）を加えている。
# ライセンスの全文は、とらのすけの THIRD_PARTY_NOTICES.md にある。
"""Delay estimation: block-wise GCC-PHAT with clock drift compensation (offline)."""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def gcc_phat_block(mic, ref, max_lag, sr, frame=512, ratio_db=6.0, others=(), min_lag=0):
    """Estimate the delay [samples] of ``ref`` bleeding into ``mic`` (positive: ref leads).

    The cross spectrum is averaged only over frames where ``ref`` dominates ``mic`` (far-end only)
    to suppress the influence of the opposite-direction bleed. With three or more mics, ``ref``
    must also dominate every signal in ``others`` (the remaining mics): while a third talker is
    active their voice bleeds into both ``mic`` and ``ref`` and would put a spurious peak at the
    difference of the two bleed delays.

    The peak is searched in lags ``min_lag .. max_lag`` only. Bleed is always a delay -- the
    partner's voice cannot reach our mic before theirs -- so ``min_lag`` is 0 by default; negative
    lags are exactly where spurious peaks land when the far-end-only frame selection is thin.

    Returns:
        tuple: (delay, peak_strength), or (None, 0) if there are no usable frames.
    """
    n = min([len(mic), len(ref)] + [len(o) for o in others]) // frame
    if n < 4:
        return None, 0.0
    hop = frame // 2
    nfft = 2 * frame
    win = np.hanning(frame)
    starts = np.arange(0, n * frame - frame, hop)
    # frame energies of every signal at once (N(N-1) pairs are scanned, so this is worth vectorizing)
    energy = lambda s_: sliding_window_view(np.asarray(s_) ** 2, frame)[starts].mean(-1)
    em = energy(mic)
    er = energy(ref)
    floor = np.percentile(er, 30) + 1e-12
    sel = (er > 10 ** (ratio_db / 10) * em) & (er > 4 * floor)
    for o in others:
        sel &= er > 10 ** (ratio_db / 10) * energy(o)
    if sel.sum() < 4:
        return None, 0.0
    S = np.zeros(nfft // 2 + 1, dtype=np.complex128)
    for s in starts[sel]:
        M = np.fft.rfft(mic[s:s + frame] * win, nfft)
        R = np.fft.rfft(ref[s:s + frame] * win, nfft)
        S += M * np.conj(R)
    S /= np.abs(S) + 1e-12
    cc = np.fft.irfft(S, nfft)  # cc[tau], negative lags wrap around to the end
    lags = np.arange(min_lag, max_lag + 1)
    vals = cc[lags % nfft]
    k = int(np.argmax(vals))
    # parabolic interpolation for sub-sample accuracy
    if 0 < k < len(vals) - 1:
        a, b, c = vals[k - 1], vals[k], vals[k + 1]
        den = a - 2 * b + c
        frac = 0.5 * (a - c) / den if den != 0 else 0.0
    else:
        frac = 0.0
    return float(lags[k] + frac), float(vals[k])


def estimate_delay(mic, ref, sr, block_sec=30.0, max_lag_ms=30.0, ratio_db=6.0, others=(),
                   min_lag_ms=0.0):
    """Estimate per-block delays and return the bulk delay and drift (samples/sample).

    ``others`` are the mics that are neither ``mic`` nor ``ref``; see :func:`gcc_phat_block`.
    ``min_lag_ms`` is the lower end of the lag search window (0 = delays only).
    """
    blk = int(block_sec * sr)
    max_lag = int(max_lag_ms * 1e-3 * sr)
    min_lag = int(round(min_lag_ms * 1e-3 * sr))
    centers, delays, strengths = [], [], []
    n = min([len(mic), len(ref)] + [len(o) for o in others])
    for s in range(0, n - blk + 1, blk):
        d, st = gcc_phat_block(mic[s:s + blk], ref[s:s + blk], max_lag, sr, ratio_db=ratio_db,
                               others=[o[s:s + blk] for o in others], min_lag=min_lag)
        if d is not None:
            centers.append(s + blk / 2)
            delays.append(d)
            strengths.append(st)
    centers, delays, strengths = map(np.asarray, (centers, delays, strengths))
    if len(delays) == 0:
        return {"bulk_delay": 0.0, "drift": 0.0, "n_blocks": 0, "n_inliers": 0, "strength": 0.0,
                "block_delays": []}
    good = strengths >= np.median(strengths) * 0.5
    med = float(np.median(delays[good]))
    # linear regression without outliers (drift estimate)
    inl = good & (np.abs(delays - med) < 0.5e-3 * sr)
    drift, intercept = 0.0, med
    if inl.sum() >= 3:
        drift, intercept = np.polyfit(centers[inl], delays[inl], 1)
    return {
        "bulk_delay": med,
        "drift": float(drift),
        "intercept": float(intercept),
        "n_blocks": int(len(delays)),
        "n_inliers": int(inl.sum()),
        # how well the two directions of a pair can be compared when they disagree
        "strength": float(np.median(strengths[inl] if inl.sum() else strengths[good])),
        "block_delays": [(float(c), float(d), float(s)) for c, d, s in zip(centers, delays, strengths)],
    }


def align_reference(ref, length, delay, margin, drift=0.0, drift_threshold=2.0):
    """Shift the reference so that it leads the mic by ``margin`` samples.

    Bleed = ref(t - delay), so delaying ref by (delay - margin) leaves a delay of ``margin`` samples
    for the adaptive filter (causal, with a short filter). ``drift`` [samples/sample] is the clock
    mismatch; time-varying compensation is applied only if the accumulated drift over the whole
    signal exceeds ``drift_threshold``.
    """
    t0 = delay - margin
    if abs(drift) * length <= drift_threshold:
        s = int(np.round(t0))
        out = np.zeros(length, dtype=ref.dtype)
        src = np.arange(length) - s
        ok = (src >= 0) & (src < len(ref))
        out[ok] = ref[src[ok]]
        return out
    # time-varying fractional delay: local cubic spline interpolation per chunk
    from scipy.interpolate import CubicSpline
    out = np.zeros(length, dtype=ref.dtype)
    step, pad = 1 << 18, 64
    for i in range(0, length, step):
        t = np.arange(i, min(i + step, length), dtype=np.float64)
        pos = t - (t0 + drift * t)
        lo = max(int(np.floor(pos.min())) - pad, 0)
        hi = min(int(np.ceil(pos.max())) + pad, len(ref))
        if hi - lo < 4:
            continue
        cs = CubicSpline(np.arange(lo, hi), ref[lo:hi], extrapolate=False)
        out[i:i + len(t)] = np.nan_to_num(cs(pos))
    return out
