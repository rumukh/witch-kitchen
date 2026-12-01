"""Shared post-processing and checks for whisper takes (Azure and local TTS)."""
import numpy as np
from scipy import signal
from scipy.linalg import solve_toeplitz

FRAME = 0.01
MAX_GAP = 0.45
XF = 0.03
LEAD, TAIL = 0.06, 0.3


def cap_pauses(x, sr, max_gap=MAX_GAP, lead=LEAD, tail=TAIL, floor_db=42):
    """Trim the edges and shorten every internal pause longer than `max_gap` seconds to `max_gap`.
    Frames quieter than `floor_db` below the loudest frame count as pause (whispers need less:
    their breath noise between phrases sits only 35-45 dB down)."""
    fr = int(FRAME * sr)
    n = len(x) // fr
    e = 20 * np.log10(np.sqrt((x[: n * fr].reshape(n, fr) ** 2).mean(1)) + 1e-9)
    act = e > e.max() - floor_db
    idx = np.where(act)[0]
    start, end = max(0, idx[0] * fr - int(lead * sr)), min(len(x), (idx[-1] + 1) * fr + int(tail * sr))
    i = idx[0]
    seg_start = start
    out = []
    while i <= idx[-1]:
        if not act[i]:
            j = i
            while j <= idx[-1] and not act[j]:
                j += 1
            gap = (j - i) * FRAME
            if gap > max_gap:
                cut_a = i * fr + int(max_gap / 2 * sr)
                cut_b = j * fr - int(max_gap / 2 * sr)
                out.append(x[seg_start:cut_a])
                seg_start = cut_b
            i = j
        else:
            i += 1
    out.append(x[seg_start:end])
    xf = int(XF * sr)
    y = out[0]
    for part in out[1:]:
        k = np.linspace(0, 1, xf)
        y = np.concatenate([y[:-xf], y[-xf:] * (1 - k) + part[:xf] * k, part[xf:]])
    f = int(0.005 * sr)
    y[:f] *= np.linspace(0, 1, f)
    y[-int(0.05 * sr):] *= np.linspace(1, 0, int(0.05 * sr))
    return y


def limit_peaks(x, sr, ceiling_db, lookahead=0.005):
    """Transparent look-ahead limiter for rare transients (whispered plosives and sibilants):
    the gain each sample needs is min-filtered over +-lookahead and smoothed with a Hann window
    of the same span, so the gain is reduced gradually and every sample ends below the ceiling."""
    from scipy.ndimage import minimum_filter1d

    need = np.minimum(1.0, 10 ** (ceiling_db / 20) / np.maximum(np.abs(x), 1e-12))
    w = 2 * int(lookahead * sr) + 1
    h = np.hanning(w + 2)[1:-1]
    g = np.convolve(minimum_filter1d(need, w, mode="nearest"), h / h.sum(), mode="same")
    return x * np.minimum(g, 1.0)


def _frames(y, frame, hop):
    if len(y) < frame:
        y = np.pad(y, (0, frame - len(y)))
    count = 1 + (len(y) - frame) // hop
    return y[np.arange(frame)[None, :] + hop * np.arange(count)[:, None]]


def _harmonicity(frames, sr, lpc_order=0, fmin=60.0, fmax=500.0):
    """Normalised autocorrelation peak in the pitch-lag range per frame (window bias removed).
    With `lpc_order` the frame is first inverse-filtered by its own LPC model, so formant ringing
    can't pass for periodicity: a voiced residual is a pulse train, a whispered one is noise."""
    n = frames.shape[1]
    window = np.hanning(n)
    m = n - lpc_order
    w = np.ones(m) if lpc_order else window
    w_ac = np.correlate(w, w, "full")[m - 1:]
    w_ac = np.maximum(w_ac / w_ac[0], 1e-3)
    lag_min, lag_max = int(sr / fmax), min(int(sr / fmin), m // 2)
    spec_len = 1 << (2 * m - 1).bit_length()
    out = np.zeros(len(frames))
    for i, frame in enumerate(frames):
        x = (frame - frame.mean()) * window
        if lpc_order:
            r = np.correlate(x, x, "full")[n - 1:n + lpc_order]
            if r[0] <= 1e-12:
                continue
            r[0] *= 1.0001
            x = signal.lfilter(np.concatenate([[1.0], solve_toeplitz(r[:lpc_order], -r[1:])]), [1.0], x)[lpc_order:]
        ac = np.fft.irfft(np.abs(np.fft.rfft(x, spec_len)) ** 2)[:m]
        if ac[0] > 1e-12:
            out[i] = float(np.clip(np.max((ac / ac[0] / w_ac)[lag_min:lag_max]), 0.0, 0.999))
    return out


def unvoiced_share(x, sr):
    """Share of speech frames with neither harmonicity (HNR < 3 dB) nor a periodic LPC residual.
    Heuristic: normal speech scores about 0.15-0.4 (consonants, breaths), a true whisper 0.75+."""
    y = signal.resample_poly(x, 16000, sr) if sr != 16000 else np.asarray(x, float)
    frames = _frames(y, 640, 160)  # 40 ms frames, 10 ms hop
    rms_db = 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12))
    active = (rms_db > rms_db.max() - 35.0) & (rms_db > -65.0)
    if active.sum() < 5:
        return None
    r = _harmonicity(frames[active], 16000)
    hnr = 10 * np.log10(r / (1 - r) + 1e-9)
    r_res = _harmonicity(frames[active], 16000, lpc_order=16)
    return round(float(np.mean((hnr < 3.0) & (r_res < 0.35))), 3)
