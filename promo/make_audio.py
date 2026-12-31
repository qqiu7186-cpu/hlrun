"""Synthesize background music + transition chimes and mix with TTS voiceovers.

Uses sidechain-style ducking so voiceover stays crystal-clear over the music bed.
Output: promo/soundtrack.wav (44100 Hz, 16-bit stereo).
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

SR = 44100
ROOT = Path(__file__).resolve().parent
tl = json.loads((ROOT / "timeline.json").read_text(encoding="utf-8"))
DUR = float(tl["duration"])
N = int(round(DUR * SR))
t = np.arange(N, dtype=np.float64) / SR


def read_wav_mono(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        assert w.getframerate() == SR, (path, w.getframerate())
        raw = w.readframes(w.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
        if w.getnchannels() == 2:
            arr = arr.reshape(-1, 2).mean(axis=1)
        return arr


def smooth_mask(mask: np.ndarray, attack_s: float = 0.25, release_s: float = 0.5) -> np.ndarray:
    # Simple exponential smoothing for attack and release of duck envelope
    out = np.zeros_like(mask, dtype=np.float64)
    a = 1.0 - np.exp(-1.0 / (attack_s * SR))
    r = 1.0 - np.exp(-1.0 / (release_s * SR))
    cur = 0.0
    # Vectorized approx via lfilter-like loop on downsampled blocks for speed (every 64 samples)
    step = 64
    vals = mask[::step]
    res = np.empty_like(vals)
    for i, v in enumerate(vals):
        coef = a if v > cur else r
        cur = cur + (coef * step) * (v - cur)
        res[i] = cur
    return np.repeat(res, step)[:N]


# ---- Voice track + ducking envelope ----
voice = np.zeros(N, dtype=np.float64)
is_vo = np.zeros(N, dtype=np.float64)
for s in tl["scenes"]:
    v = read_wav_mono(s["file"])
    # Trim very long digital silence tails on macOS say output (keep natural pause <0.15s)
    non_sil = np.where(np.abs(v) > 0.004)[0]
    if len(non_sil) > 0:
        end_idx = min(len(v), int(non_sil[-1] + 0.18 * SR))
        v = v[:end_idx]
    start = int(round(s["vo_start"] * SR))
    end = min(N, start + len(v))
    voice[start:end] += v[: end - start] * 1.05
    # Duck window covers speech + slight margin
    ds = max(0, int((s["vo_start"] - 0.25) * SR))
    de = min(N, int((s["vo_start"] + len(v) / SR + 0.45) * SR))
    is_vo[ds:de] = 1.0

# Broadcast-style RMS loudness normalization per VO clip so every sentence sits at consistent loudness
target_rms = 0.135  # ~ -17.4 dBFS speech RMS
for s in tl["scenes"]:
    st = int(round(s["vo_start"] * SR))
    en = min(N, st + int(s["dur"] * SR))
    seg = voice[st:en]
    r = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0
    if r > 1e-4:
        gain = target_rms / r
        # Prevent transient peaks from clipping after gain
        pmax = float(np.max(np.abs(seg)))
        if pmax * gain > 0.93:
            gain = 0.93 / max(pmax, 1e-6)
        voice[st:en] = seg * gain

# ---- Background music: 110 BPM warm Rhodes-style pad + gentle pluck arpeggio + soft pulse ----
bpm = 110.0
beat = 60.0 / bpm
music = np.zeros(N, dtype=np.float64)

# Four-chord progression (Hz): Cmaj9 -> Am9 -> Fmaj7 -> G6
chords = [
    [130.81, 164.81, 196.00, 246.94, 293.66],
    [110.00, 130.81, 164.81, 196.00, 246.94],
    [87.31, 130.81, 174.61, 220.00, 329.63],
    [98.00, 123.47, 146.83, 196.00, 246.94],
]

chord_dur = 4 * beat
num_chords = int(np.ceil(DUR / chord_dur)) + 1
for ci in range(num_chords):
    t0 = ci * chord_dur
    t1 = min(DUR, (ci + 1) * chord_dur + 0.35)
    if t0 >= DUR:
        break
    i0, i1 = int(t0 * SR), int(t1 * SR)
    tt = (np.arange(i1 - i0, dtype=np.float64) / SR)
    dur_seg = len(tt) / SR
    # Smooth attack & release envelope
    env = np.minimum(1.0, tt / 0.45) * np.minimum(1.0, np.maximum(0.0, (t1 - t0 - tt) / 0.6))
    chord = chords[ci % len(chords)]
    pad = np.zeros_like(tt)
    for f in chord:
        pad += np.sin(2 * np.pi * f * tt) + 0.22 * np.sin(2 * np.pi * 2 * f * tt + 0.3)
    pad *= 0.018 / len(chord)
    music[i0:i1] += pad * env

# Gentle pluck arpeggio on eighth notes (sparse, very soft so speech is foreground)
rng = np.random.default_rng(42)
eighth = beat / 2
num_e = int(np.ceil(DUR / eighth))
for ei in range(num_e):
    t0 = ei * eighth
    if t0 >= DUR:
        break
    ci = int(t0 // chord_dur)
    chord = chords[ci % len(chords)]
    # Melody pattern picking upper chord tones
    pat = [2, 3, 4, 3, 1, 3, 4, 2]
    f = chord[pat[ei % len(pat)] % len(chord)] * 2.0
    seg_len = int(0.28 * SR)
    i0 = int(t0 * SR)
    i1 = min(N, i0 + seg_len)
    if i1 <= i0:
        continue
    tt = np.arange(i1 - i0, dtype=np.float64) / SR
    env = (1 - np.exp(-tt * 180)) * np.exp(-tt * 11)
    tone = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * env
    gain = 0.020 if (ei % 2 == 0) else 0.013
    music[i0:i1] += tone * gain

# Soft kick on every 2 beats + light shaker tick on offbeats (very subtle groove)
num_beats = int(np.ceil(DUR / beat))
for bi in range(num_beats):
    t0 = bi * beat
    i0 = int(t0 * SR)
    # Kick on beats 0 and 2 of each bar
    if bi % 2 == 0:
        L = int(0.16 * SR)
        i1 = min(N, i0 + L)
        tt = np.arange(i1 - i0, dtype=np.float64) / SR
        freq = 45 + 75 * np.exp(-tt * 38)
        phase = 2 * np.pi * np.cumsum(freq) / SR
        music[i0:i1] += 0.075 * np.sin(phase) * np.exp(-tt * 20)
    # Offbeat soft shaker
    ts = t0 + beat / 2
    js = int(ts * SR)
    Ls = int(0.045 * SR)
    je = min(N, js + Ls)
    if je > js:
        noise = rng.normal(0, 1, je - js)
        # High-pass rough filter via diff
        hp = np.diff(noise, prepend=0.0)
        music[js:je] += hp * 0.0035 * np.exp(-np.arange(je - js) / (SR * 0.012))

# Scene transition chimes + milestone chime
def add_chime(start_s: float, freqs: list[float], gain: float = 0.05, decay: float = 2.4):
    i0 = max(0, int(start_s * SR))
    L = int(0.9 * SR)
    i1 = min(N, i0 + L)
    if i1 <= i0:
        return
    tt = np.arange(i1 - i0, dtype=np.float64) / SR
    wave_sum = sum(np.sin(2 * np.pi * f * tt) for f in freqs) / len(freqs)
    music[i0:i1] += wave_sum * gain * (1 - np.exp(-tt * 200)) * np.exp(-tt * decay)

for si, s in enumerate(tl["scenes"]):
    if si > 0:
        add_chime(s["start"] + 0.05, [523.25, 783.99], 0.045, 3.0)
# Positive milestone chimes at CartPole 500 and dispatch KPI reveal
s4 = tl["scenes"][3]["start"]
add_chime(s4 + 5.6, [659.25, 880.0, 1318.5], 0.06, 2.5)
s5 = tl["scenes"][4]["start"]
add_chime(s5 + 2.5, [587.33, 880.0], 0.05, 2.8)

# Duck music under voiceover
duck_env = smooth_mask(is_vo, 0.18, 0.45)
music_gain = 0.36 * (1 - 0.48 * duck_env)  # music reduced by ~48% during VO
music *= music_gain

# Master mix with slight stereo width on music only
left = voice + music
# Haas-lite stereo on music via tiny delay on right
delay_samp = int(0.006 * SR)
right_music = np.concatenate([np.zeros(delay_samp), music[:-delay_samp]])
right = voice + right_music

mix = np.stack([left, right], axis=1)
# Global fade in 0.5s and fade out last 1.8s
fade_in = np.minimum(1.0, t / 0.5)
fade_out = np.minimum(1.0, (DUR - t) / 1.8)
mix *= (fade_in * fade_out)[:, None]
# Peak limit cleanly
peak = np.max(np.abs(mix))
if peak > 0.95:
    mix *= 0.95 / peak

pcm = np.clip(mix * 32767.0, -32768, 32767).astype(np.int16)
out_path = ROOT / "soundtrack.wav"
with wave.open(str(out_path), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print(f"soundtrack written: {out_path} ({DUR:.2f}s, peak={np.max(np.abs(mix)):.3f})")
