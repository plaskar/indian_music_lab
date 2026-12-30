"""
hindustani_talas.py — 10 Classical Hindustani Talas with Gharana Nuances & Tabla Synth
======================================================================================
Includes:
  - 10 foundational Hindustani Talas (Teental, Jhaptal, Rupak, Ektaal, Dadra,
    Keherwa, Deepchandi, Dhamar, Ada Chautaal, Pancham Sawari)
  - Authentic syllabic thekas (bols), matra counts, vibhag groupings, Sam/Tali/Khali
  - Gharana / regional performance variations (Delhi, Punjab, Benares, Lucknow, Farrukhabad)
  - Physical-inspired Dayan + Bayan tabla synthesizer (upgraded with gharana timbre profiles,
    real WAV sample override via SAMPLE_DIR, Tanpura drone, and optional MP3 export via ffmpeg)

Quick Start:
    import hindustani_talas as ht
    ht.list_talas()
    ht.describe_tala("teental")
    ht.render_tala("teental", gharana="delhi", bpm=140, cycles=2, out_file="teental.wav")
"""

import math
import os
import shutil
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt, resample_poly

SR = 44100
DEFAULT_SA = 277.18  # C#4 (classic concert tabla tuning)
SAMPLE_DIR = None    # Optional: set to "./samples" with dha.wav, na.wav, etc.

# ------------------------------------------------------------------------------
# GHARANA TIMBRE PROFILES
# Each gharana colors the same bol differently:
#   - Delhi: crisp edge-rim (kinar) Na/Ta, tight Ti-Te, balanced Bayan
#   - Punjab: bold, resonant Pakhawaj-rooted Bayan (heavy Ghe/Dha), open ring
#   - Benares: open, booming Bayan with prominent wrist meend & expressive Dhin
#   - Lucknow: sweet, melodic Sur (maidan) focus, lyrical balance
#   - Farrukhabad: crisp articulation, shimmering high overtones, agile Ti-Ra-Ki-Ta
# ------------------------------------------------------------------------------
GHARANA_PROFILES = {
    "delhi": {
        "description": "Crisp kinar (rim) articulation, nimble two-finger Ti-Te, refined Bayan.",
        "bayan_gain": 0.66,
        "bayan_glide_hz": (78.0, 114.0),
        "dayan_brightness": 1.15,
        "decay_scale": 1.08,
        "swing": 0.0,
    },
    "punjab": {
        "description": "Pakhawaj-influenced power, deep resonant Bayan, bold open strokes.",
        "bayan_gain": 0.88,
        "bayan_glide_hz": (68.0, 108.0),
        "dayan_brightness": 0.92,
        "decay_scale": 0.86,
        "swing": 0.015,
    },
    "benares": {
        "description": "Open, resonant Bayan with expressive pitch-bends (meend) and folk-classical warmth.",
        "bayan_gain": 0.82,
        "bayan_glide_hz": (72.0, 122.0),
        "dayan_brightness": 1.0,
        "decay_scale": 0.90,
        "swing": 0.02,
    },
    "lucknow": {
        "description": "Sweet, lyrical kathak-companion tone; singing maidan (sur) resonance.",
        "bayan_gain": 0.74,
        "bayan_glide_hz": (76.0, 118.0),
        "dayan_brightness": 0.98,
        "decay_scale": 0.94,
        "swing": 0.01,
    },
    "farrukhabad": {
        "description": "Articulate, sparkling overtones built for intricate gat, chalan, and rapid bols.",
        "bayan_gain": 0.72,
        "bayan_glide_hz": (75.0, 115.0),
        "dayan_brightness": 1.12,
        "decay_scale": 1.02,
        "swing": 0.0,
    },
}

# ------------------------------------------------------------------------------
# 10 CLASSICAL HINDUSTANI TALAS
# Each tala stores:
#   - matras: total beats in one cycle (avartan)
#   - vibhag: list of beat-group sizes
#   - claps:  symbols per vibhag ("X"=Sam, "2","3"...=Tali, "0"=Khali)
#   - default_bpm: typical Madhya-laya performance tempo
#   - subdiv: slots per matra in the theka list (1 = barabar, 2 = dugun detail)
#   - theka: canonical syllabic bol sequence (length = matras * subdiv)
#   - gharana_variants: alternative authentic bol phrasings used across gharanas
#   - notes: musical context & listening tips
# ------------------------------------------------------------------------------
HINDUSTANI_TALAS = {
    "teental": {
        "name": "Teental (Tritaal)",
        "matras": 16,
        "vibhag": [4, 4, 4, 4],
        "claps": ["X", "2", "0", "3"],
        "default_bpm": 136,
        "subdiv": 1,
        "theka": [
            "Dha", "Dhin", "Dhin", "Dha",   # 1-4  (Sam - X)
            "Dha", "Dhin", "Dhin", "Dha",   # 5-8  (Tali - 2)
            "Dha", "Tin",  "Tin",  "Ta",    # 9-12 (Khali - 0)
            "Ta",  "Dhin", "Dhin", "Dha",   # 13-16 (Tali - 3)
        ],
        "gharana_variants": {
            "delhi": [
                "Dha", "Dhin", "Dhin", "Dha",
                "Dha", "Dhin", "Dhin", "Dha",
                "Na",  "Tin",  "Tin",  "Ta",
                "Te",  "Dhin", "Dhin", "Dha",
            ],
            "benares": [
                "Dha", "Dhin", "Dhin", "Dha",
                "Dha", "Dhin", "Dhin", "Dha",
                "Dha", "Tin",  "Tin",  "Ta",
                "Ti",  "Dhin", "Dhin", "Dha",
            ],
            "punjab": [
                "Dha", "Dhin", "Dhin", "Dha",
                "Ghe", "Dhin", "Dhin", "Dha",
                "Dha", "Tin",  "Tin",  "Na",
                "Ke",  "Dhin", "Dhin", "Dha",
            ],
        },
        "notes": "The king of Hindustani talas. Symmetric 4+4+4+4 structure; notice the dramatic release of bass on beat 9 (Khali) before Dhin pulls you back toward Sam.",
    },
    "jhaptal": {
        "name": "Jhaptal",
        "matras": 10,
        "vibhag": [2, 3, 2, 3],
        "claps": ["X", "2", "0", "3"],
        "default_bpm": 124,
        "subdiv": 1,
        "theka": [
            "Dhi", "Na",          # 1-2  (X)
            "Dhi", "Dhi", "Na",   # 3-5  (2)
            "Ti",  "Na",          # 6-7  (0 - Khali)
            "Dhi", "Dhi", "Na",   # 8-10 (3)
        ],
        "gharana_variants": {
            "lucknow": [
                "Dhi", "Na",
                "Dhi", "Dhi", "Na",
                "Tin", "Na",
                "Dhi", "Dhi", "Na",
            ],
            "punjab": [
                "Dhin", "Na",
                "Dhin", "Dhin", "Na",
                "Tin",  "Na",
                "Dhin", "Dhin", "Na",
            ],
        },
        "notes": "Asymmetric 10-beat cycle (2+3+2+3) with a hypnotic, limping grace. Very popular for madhya-laya khayal and instrumental gats.",
    },
    "rupak": {
        "name": "Rupak Tala",
        "matras": 7,
        "vibhag": [3, 2, 2],
        "claps": ["0/X", "2", "3"],
        "default_bpm": 120,
        "subdiv": 1,
        "theka": [
            "Tin", "Tin", "Na",   # 1-3 (Khali on Sam!)
            "Dhi", "Na",          # 4-5 (2)
            "Dhi", "Na",          # 6-7 (3)
        ],
        "gharana_variants": {
            "delhi": [
                "Tin", "Tin", "Na",
                "Dhi", "Na",
                "Dhi", "Na",
            ],
            "benares": [
                "Tin", "Ti",  "Na",
                "Dhin", "Na",
                "Dhin", "Na",
            ],
        },
        "notes": "Uniquely begins on a Khali (open treble Tin, no bass!) on Beat 1—giving 7 beats a weightless, floating lift before Bayan drops on Beat 4.",
    },
    "ektaal": {
        "name": "Ektaal",
        "matras": 12,
        "vibhag": [2, 2, 2, 2, 2, 2],
        "claps": ["X", "0", "2", "0", "3", "4"],
        "default_bpm": 132,
        "subdiv": 2,
        "theka": [
            # 12 matras x 2 slots = 24 slots so Ti-Ra-Ki-Ta and Tu-Na-Kat-Ta breathe authentically
            "Dhin", "-",  "Dhin", "-",    # 1-2  (X)
            "Dha",  "Ge", "Ti",   "Ra",   # 3-4  (0) -> Dha-Ge Ti-Ra-Ki-Ta compressed cleanly
            "Tu",   "-",  "Na",   "-",    # 5-6  (2)
            "Kat",  "-",  "Ta",   "-",    # 7-8  (0)
            "Dha",  "Ge", "Ti",   "Ra",   # 9-10 (3)
            "Dhi",  "-",  "Na",   "-",    # 11-12 (4)
        ],
        "gharana_variants": {
            "delhi": [
                "Dhin", "-",  "Dhin", "-",
                "Dha",  "Ge", "Te",   "Te",
                "Tu",   "-",  "Na",   "-",
                "Ke",   "-",  "Ta",   "-",
                "Dha",  "Ge", "Te",   "Te",
                "Dhi",  "-",  "Na",   "-",
            ],
            "farrukhabad": [
                "Dhin", "-",  "Dhin", "-",
                "Dha",  "Ge", "Ki",   "Ta",
                "Tun",  "-",  "Na",   "-",
                "Kat",  "-",  "Ta",   "-",
                "Dha",  "Ge", "Ki",   "Ta",
                "Dhi",  "-",  "Na",   "-",
            ],
        },
        "notes": "12-beat concert powerhouse used both ultra-slow (vilambit khayal) and blazing fast (drut). Packed with rich bol variety (Dhin, DhaGe, TiRa, TuNa, KatTa).",
    },
    "dadra": {
        "name": "Dadra Tala",
        "matras": 6,
        "vibhag": [3, 3],
        "claps": ["X", "0"],
        "default_bpm": 144,
        "subdiv": 1,
        "theka": [
            "Dha", "Dhi", "Na",   # 1-3 (X)
            "Dha", "Tu",  "Na",   # 4-6 (0)
        ],
        "gharana_variants": {
            "benares": [
                "Dha", "Dhin", "Na",
                "Dha", "Tin",  "Na",
            ],
            "lucknow": [
                "Dha", "Ti",  "Na",
                "Ta",  "Dhi", "Na",
            ],
        },
        "notes": "Lilting 6-beat waltz-like cycle (3+3) favored in light classical Dadra, Ghazals, Bhajans, and folk-fusion grooves.",
    },
    "keherwa": {
        "name": "Keherwa Tala",
        "matras": 8,
        "vibhag": [4, 4],
        "claps": ["X", "0"],
        "default_bpm": 152,
        "subdiv": 1,
        "theka": [
            "Dha", "Ge", "Na",  "Ti",   # 1-4 (X)
            "Na",  "Ka", "Dhi", "Na",   # 5-8 (0)
        ],
        "gharana_variants": {
            "punjab": [
                "Dha", "Ge", "Na",  "Ti",
                "Ta",  "Ke", "Dhin", "Na",
            ],
            "benares": [
                "Dha", "Ge", "Na",  "Tin",
                "Na",  "Ke", "Dhin", "Ge",
            ],
        },
        "notes": "Driving 8-beat groove (4+4), backbone of qawwali, ghazal, folk, and Bollywood. The syncopated Bayan 'Ge' on beat 2 gives it irresistible bounce.",
    },
    "deepchandi": {
        "name": "Deepchandi (Chanchar)",
        "matras": 14,
        "vibhag": [3, 4, 3, 4],
        "claps": ["X", "2", "0", "3"],
        "default_bpm": 116,
        "subdiv": 1,
        "theka": [
            "Dha", "Dhin", "-",           # 1-3   (X)  <- breath on beat 3!
            "Dha", "Dha",  "Dhin", "-",   # 4-7   (2)  <- breath on beat 7!
            "Ta",  "Tin",  "-",           # 8-10  (0)
            "Dha", "Dha",  "Dhin", "-",   # 11-14 (3)
        ],
        "gharana_variants": {
            "benares": [
                "Dha", "Dhin", "-",
                "Dha", "Ge",   "Tin",  "-",
                "Ta",  "Tin",  "-",
                "Dha", "Ge",   "Dhin", "-",
            ],
            "lucknow": [
                "Dha", "Dhin", "-",
                "Dha", "Dha",  "Tin",  "-",
                "Ta",  "Tin",  "-",
                "Dha", "Dha",  "Dhin", "-",
            ],
        },
        "notes": "Sensual, swaying 14-beat cycle (3+4+3+4) defined by open rests ('-') that let singers weave lush Thumri and Hori ornamentations.",
    },
    "dhamar": {
        "name": "Dhamar Tala",
        "matras": 14,
        "vibhag": [5, 2, 3, 4],
        "claps": ["X", "2", "0", "3"],
        "default_bpm": 126,
        "subdiv": 1,
        "theka": [
            "Ka",  "Dhi", "Ta",  "Dhi", "Ta",   # 1-5   (X)
            "Dha", "-",                         # 6-7   (2)
            "Ge",  "Ti",  "Ta",                 # 8-10  (0)
            "Ti",  "Ta",  "Ta",  "-",           # 11-14 (3)
        ],
        "gharana_variants": {
            "punjab": [
                "Kat", "Dhi", "Te", "Dhi", "Te",
                "Dha", "-",
                "Ghe", "Ti",  "Te",
                "Ti",  "Te",  "Ta", "-",
            ],
        },
        "notes": "Ancient asymmetric 14-beat cycle (5+2+3+4) rooted in Pakhawaj and Dhrupad-Dhamar spring songs. Notice the dramatic 5-beat opening phrase.",
    },
    "ada_chautaal": {
        "name": "Ada Chautaal",
        "matras": 14,
        "vibhag": [2, 2, 2, 2, 2, 2, 2],
        "claps": ["X", "2", "0", "3", "0", "4", "0"],
        "default_bpm": 130,
        "subdiv": 1,
        "theka": [
            "Dhin", "Ti",   # 1-2   (X)
            "Dha",  "Ge",   # 3-4   (2)
            "Tu",   "Na",   # 5-6   (0)
            "Kat",  "Ta",   # 7-8   (3)
            "Ti",   "Te",   # 9-10  (0)
            "Dhi",  "Na",   # 11-12 (4)
            "Dhi",  "Na",   # 13-14 (0)
        ],
        "gharana_variants": {
            "farrukhabad": [
                "Dhin", "Te",
                "Dha",  "Ge",
                "Tun",  "Na",
                "Kat",  "Ta",
                "Ti",   "Ra",
                "Dhi",  "Na",
                "Dhi",  "Na",
            ],
        },
        "notes": "14-beat cycle divided into seven crisp 2-beat vibhags (alternating tali and khali). A favorite for virtuosic khayal and cross-rhythmic laykari.",
    },
    "pancham_sawari": {
        "name": "Pancham Sawari",
        "matras": 15,
        "vibhag": [3, 4, 4, 4],
        "claps": ["X", "2", "0", "3"],
        "default_bpm": 134,
        "subdiv": 2,
        "theka": [
            # 15 matras x 2 = 30 slots — classic concert 15-beat majesty!
            "Dhi", "-",  "Na",  "-",  "Dhi", "Dhi",                # 1-3   (X)
            "Kat", "-",  "Dhi", "-",  "Dhi", "-",  "Na",  "-",     # 4-7   (2)
            "Dhi", "Dhi","Ti",  "Na", "Ti",  "Te", "Kat", "-",     # 8-11  (0)
            "Tu",  "-",  "Na",  "-",  "Kat", "Ta", "Dhi", "Na",    # 12-15 (3)
        ],
        "gharana_variants": {
            "delhi": [
                "Dhi", "-",  "Na",  "-",  "Dhi", "Dhi",
                "Ke",  "-",  "Dhi", "-",  "Dhi", "-",  "Na",  "-",
                "Dhi", "Dhi","Tin", "Na", "Ti",  "Te", "Ke",  "-",
                "Tu",  "-",  "Na",  "-",  "Ki",  "Ta", "Dhi", "Na",
            ],
        },
        "notes": "Majestic 15-beat concert tala (3+4+4+4), a cousin to your 15-beat Shakti experiments. Rich with open Dhi, crisp Kat, and galloping double-time accents.",
    },
}


# ==============================================================================
# DSP & TABLA SYNTHESIS ENGINE (GHARANA-AWARE)
# ==============================================================================
def _bandpass(sig, low, high, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, [max(20.0, low) / nyq, min(nyq - 50.0, high) / nyq], btype="band")
    return filtfilt(b, a, sig)


def _lowpass(sig, cutoff, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, min(nyq - 50.0, cutoff) / nyq, btype="low")
    return filtfilt(b, a, sig)


def _synth_dayan_na(dur=0.28, pitch=DEFAULT_SA, accent=1.0, prof=None):
    prof = prof or GHARANA_PROFILES["delhi"]
    ds = prof["decay_scale"]
    br = prof["dayan_brightness"]
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.24 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 11 * ds)
        + 0.72 * np.sin(2 * np.pi * (2 * pitch) * t) * np.exp(-t * 13 * ds)
        + 0.45 * br * np.sin(2 * np.pi * (3 * pitch) * t) * np.exp(-t * 18 * ds)
        + 0.22 * br * np.sin(2 * np.pi * (4 * pitch) * t) * np.exp(-t * 26 * ds)
        + 0.10 * br * np.sin(2 * np.pi * (5.03 * pitch) * t) * np.exp(-t * 38 * ds)
    )
    attack = _bandpass(np.random.randn(len(t)), 1200, 6500) * np.exp(-t * 160) * 0.55 * br
    env = 1 - np.exp(-t * 950)
    return (sig + attack) * env * accent * 0.72


def _synth_dayan_tin(dur=0.34, pitch=DEFAULT_SA, accent=1.0, prof=None):
    prof = prof or GHARANA_PROFILES["delhi"]
    ds = prof["decay_scale"]
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.68 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 8.2 * ds)
        + 0.54 * np.sin(2 * np.pi * (2 * pitch) * t) * np.exp(-t * 11 * ds)
        + 0.20 * np.sin(2 * np.pi * (3 * pitch) * t) * np.exp(-t * 16 * ds)
        + 0.08 * np.sin(2 * np.pi * (4 * pitch) * t) * np.exp(-t * 24 * ds)
    )
    attack = _bandpass(np.random.randn(len(t)), 800, 4200) * np.exp(-t * 140) * 0.30
    env = 1 - np.exp(-t * 820)
    return (sig + attack) * env * accent * 0.74


def _synth_dayan_tun(dur=0.38, pitch=DEFAULT_SA * 0.96, accent=1.0, prof=None):
    prof = prof or GHARANA_PROFILES["delhi"]
    ds = prof["decay_scale"]
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.82 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 7.2 * ds)
        + 0.35 * np.sin(2 * np.pi * (1.98 * pitch) * t) * np.exp(-t * 12 * ds)
        + 0.14 * np.sin(2 * np.pi * (2.95 * pitch) * t) * np.exp(-t * 18 * ds)
    )
    attack = _bandpass(np.random.randn(len(t)), 500, 2800) * np.exp(-t * 130) * 0.25
    env = 1 - np.exp(-t * 700)
    return (sig + attack) * env * accent * 0.74


def _synth_dayan_damped(dur=0.09, freq=420.0, accent=1.0, prof=None):
    prof = prof or GHARANA_PROFILES["delhi"]
    br = prof["dayan_brightness"]
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    pitch_drop = freq * (1 + 0.35 * np.exp(-t * 90))
    phase = 2 * np.pi * np.cumsum(pitch_drop) / SR
    body = np.sin(phase) * np.exp(-t * 58) * 0.65
    slap = _bandpass(np.random.randn(len(t)), 700, 4400) * np.exp(-t * 110) * 0.65 * br
    env = 1 - np.exp(-t * 1200)
    return (body + slap) * env * accent * 0.74


def _synth_bayan_ge(dur=0.40, accent=1.0, prof=None, deep=False):
    prof = prof or GHARANA_PROFILES["delhi"]
    f_start, f_end = prof["bayan_glide_hz"]
    if deep:
        f_start *= 0.92
        f_end *= 1.05
    ds = prof["decay_scale"]
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = f_start + (f_end - f_start) * (1 - np.exp(-t * 10.5))
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sig = (
        0.95 * np.sin(phase) * np.exp(-t * 6.5 * ds)
        + 0.36 * np.sin(2 * phase + 0.2) * np.exp(-t * 11.2 * ds)
        + 0.12 * np.sin(3 * phase) * np.exp(-t * 17.5 * ds)
    )
    thump = _lowpass(np.random.randn(len(t)), 320) * np.exp(-t * 95) * 0.45
    env = 1 - np.exp(-t * 500)
    return (sig + thump) * env * accent * 0.85


def _synth_bayan_ke(dur=0.08, accent=1.0, crisp=False):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    high = 2200 if crisp else 1400
    slap = _bandpass(np.random.randn(len(t)), 180, high) * np.exp(-t * 95) * 0.78
    thud = np.sin(2 * np.pi * (175 if crisp else 145) * t) * np.exp(-t * 65) * 0.40
    return (slap + thud) * accent * 0.68


_SAMPLE_CACHE = {}

def _load_real_sample(bol):
    if not SAMPLE_DIR:
        return None
    key = (SAMPLE_DIR, bol.lower())
    if key in _SAMPLE_CACHE:
        return _SAMPLE_CACHE[key]
    path = os.path.join(SAMPLE_DIR, f"{bol.lower()}.wav")
    if not os.path.exists(path):
        _SAMPLE_CACHE[key] = None
        return None
    file_sr, data = wavfile.read(path)
    if data.ndim > 1:
        data = data.mean(axis=1)
    data = data.astype(np.float32)
    if file_sr != SR:
        g = math.gcd(file_sr, SR)
        data = resample_poly(data, SR // g, file_sr // g)
    data /= (np.max(np.abs(data)) + 1e-9)
    _SAMPLE_CACHE[key] = data
    return data


def render_bol(bol, accent=1.0, sa_freq=DEFAULT_SA, gharana="delhi"):
    """Synthesize a single Hindustani tabla bol with gharana-specific timbre."""
    b = bol.strip().lower()
    if b in ("-", "", "rest", "s"):
        return np.zeros(int(SR * 0.04))

    real = _load_real_sample(b)
    if real is not None:
        return real * accent

    prof = GHARANA_PROFILES.get(gharana.lower(), GHARANA_PROFILES["delhi"])
    bg = prof["bayan_gain"]

    if b == "dha":
        g = _synth_bayan_ge(0.40, accent, prof)
        n = _synth_dayan_na(0.40, sa_freq, accent, prof)
        return bg * g + 0.62 * n
    elif b in ("dhi", "dhin"):
        g = _synth_bayan_ge(0.40, accent, prof)
        ti = _synth_dayan_tin(0.40, sa_freq, accent, prof)
        return bg * g + 0.62 * ti
    elif b in ("dhe", "dhet"):
        g = _synth_bayan_ge(0.36, accent, prof, deep=True)
        d = _synth_dayan_damped(0.36, 380.0, accent * 0.9, prof)
        return bg * g + 0.50 * d
    elif b in ("na", "ta"):
        return _synth_dayan_na(0.28, sa_freq, accent, prof)
    elif b == "tin":
        return _synth_dayan_tin(0.34, sa_freq, accent, prof)
    elif b in ("tu", "tun"):
        return _synth_dayan_tun(0.38, sa_freq * 0.97, accent, prof)
    elif b == "ti":
        return _synth_dayan_damped(0.09, 495.0, accent * 0.92, prof)
    elif b in ("te", "re"):
        return _synth_dayan_damped(0.09, 365.0, accent * 0.86, prof)
    elif b == "ra":
        return _synth_dayan_damped(0.08, 535.0, accent * 0.84, prof)
    elif b in ("ki", "ke", "ka"):
        return _synth_bayan_ke(0.08, accent * 0.88, crisp=False)
    elif b == "kat":
        return _synth_bayan_ke(0.09, accent * 1.05, crisp=True)
    elif b in ("ge", "ghe", "ga"):
        return _synth_bayan_ge(0.38, accent, prof, deep=(b == "ghe"))
    else:
        return _synth_dayan_damped(0.08, 420.0, accent * 0.78, prof)


def synth_tanpura(total_samples, sa=DEFAULT_SA / 2.0, level=0.042):
    """Warm 4-string Hindustani tanpura drone (Pa - Sa - Sa - low Sa)."""
    freqs = [sa * 1.5, sa, sa * 1.0015, sa * 0.5]
    drone = np.zeros(total_samples)
    pluck_interval = 1.15
    for idx in range(int(total_samples / (SR * pluck_interval)) + 1):
        start = int(idx * pluck_interval * SR)
        f = freqs[idx % 4]
        dur = min(3.8, (total_samples - start) / SR)
        if dur <= 0.05:
            break
        lt = np.linspace(0, dur, int(dur * SR), endpoint=False)
        s = np.zeros_like(lt)
        for h in range(1, 9):
            wobble = 1.0 + 0.14 * np.sin(2 * np.pi * (0.4 + 0.1 * h) * lt)
            s += (1.0 / (h ** 1.15)) * wobble * np.sin(2 * np.pi * f * h * lt)
        env = (1 - np.exp(-lt * 14)) * np.exp(-lt * 0.85)
        seg = s * env * level
        drone[start:start + len(seg)] += seg
    return _lowpass(drone, 2400)


def build_tala_accents(tala_key, sam=1.32, tali=1.12, khali=0.98, weak=0.76):
    """Build per-slot accent multipliers from a tala's vibhag and Sam/Tali/Khali map."""
    t = HINDUSTANI_TALAS[tala_key.lower()]
    subdiv = t["subdiv"]
    accents = []
    for v_size, clap in zip(t["vibhag"], t["claps"]):
        if "X" in clap:
            head = sam
        elif clap == "0":
            head = khali
        else:
            head = tali
        slots = v_size * subdiv
        accents.extend([head] + [weak] * (slots - 1))
    return accents


def render_bol_sequence(bols, bpm=132, subdiv=1, accents=None, sa_freq=DEFAULT_SA,
                        gharana="delhi", add_drone=True, out_file="tabla_out.wav",
                        export_mp3=False, seed=42):
    """Render any list of Hindustani tabla bols to WAV (and optionally MP3 via ffmpeg)."""
    np.random.seed(seed)
    prof = GHARANA_PROFILES.get(gharana.lower(), GHARANA_PROFILES["delhi"])
    step_sec = 60.0 / (bpm * subdiv)
    step_samples = int(SR * step_sec)
    total_samples = len(bols) * step_samples + int(SR * 1.2)
    mix = np.zeros(total_samples)

    for i, bol in enumerate(bols):
        if bol.strip() in ("-", "", "rest"):
            continue
        acc = accents[i] if (accents is not None and i < len(accents)) else 1.0
        swing_offset = int(prof["swing"] * step_samples) if (i % 2 == 1) else 0
        jitter = int(np.random.uniform(-0.0025, 0.0025) * SR)
        vel = acc * np.random.uniform(0.94, 1.05)
        start = max(0, i * step_samples + swing_offset + jitter)
        stroke = render_bol(bol, accent=vel, sa_freq=sa_freq, gharana=gharana)
        end = min(total_samples, start + len(stroke))
        mix[start:end] += stroke[:end - start]

    if add_drone:
        mix += synth_tanpura(total_samples, sa=sa_freq / 2.0)

    fade_len = min(int(SR * 0.55), total_samples)
    mix[-fade_len:] *= np.linspace(1.0, 0.0, fade_len)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = np.tanh((mix / peak) * 1.15) * 0.92
    wavfile.write(out_file, SR, (mix * 32767).astype(np.int16))

    if export_mp3 and shutil.which("ffmpeg"):
        mp3_file = os.path.splitext(out_file)[0] + ".mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", out_file, "-b:a", "192k", mp3_file],
            check=False,
        )
        return mp3_file
    return out_file


def render_tala(tala_key, gharana="delhi", bpm=None, cycles=2, sa_freq=DEFAULT_SA,
                add_drone=True, out_file=None, export_mp3=False):
    """Render one of the 10 Hindustani talas in a chosen gharana style, ending cleanly on Sam."""
    key = tala_key.lower()
    if key not in HINDUSTANI_TALAS:
        raise ValueError(f"Unknown tala '{tala_key}'. Available: {list(HINDUSTANI_TALAS.keys())}")
    t = HINDUSTANI_TALAS[key]
    bols_cycle = t.get("gharana_variants", {}).get(gharana.lower(), t["theka"])
    acc_cycle = build_tala_accents(key)
    final_sam = [bols_cycle[0]]  # Resolves on Sam!
    seq = bols_cycle * cycles + final_sam
    acc = acc_cycle * cycles + [1.36]

    use_bpm = bpm if bpm is not None else t["default_bpm"]
    out = out_file or f"hindustani_{key}_{gharana.lower()}.wav"
    return render_bol_sequence(
        seq, bpm=use_bpm, subdiv=t["subdiv"], accents=acc,
        sa_freq=sa_freq, gharana=gharana, add_drone=add_drone,
        out_file=out, export_mp3=export_mp3,
    )


def list_talas():
    """Print a clean table of all 10 Hindustani Talas."""
    print(f"{'Key':<16} {'Name':<24} {'Matras':>6}  {'Vibhag':<18} {'Claps'}")
    print("-" * 82)
    for k, v in HINDUSTANI_TALAS.items():
        vib = "+".join(map(str, v["vibhag"]))
        claps = " ".join(v["claps"])
        print(f"{k:<16} {v['name']:<24} {v['matras']:>6}  {vib:<18} {claps}")


def describe_tala(tala_key, gharana="delhi"):
    """Print the vibhag-aligned bol notation and gharana notes for a tala."""
    key = tala_key.lower()
    t = HINDUSTANI_TALAS[key]
    bols = t.get("gharana_variants", {}).get(gharana.lower(), t["theka"])
    sub = t["subdiv"]
    print(f"=== {t['name']} ({t['matras']} matras | Gharana: {gharana.title()}) ===")
    print(f"Vibhag: {' + '.join(map(str, t['vibhag']))}  |  Claps: {' | '.join(t['claps'])}")
    idx = 0
    parts = []
    for size, clap in zip(t["vibhag"], t["claps"]):
        seg = bols[idx:idx + size * sub]
        parts.append(f"[{clap}] " + " ".join(seg))
        idx += size * sub
    print("Theka:  " + "  |  ".join(parts))
    print(f"Notes:  {t['notes']}")


if __name__ == "__main__":
    list_talas()
    print()
    describe_tala("rupak", gharana="benares")
