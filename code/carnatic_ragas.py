"""
carnatic_ragas.py — 10 Classical Carnatic Ragas with Root/Kattai Selection & Gamaka Synth
=========================================================================================
Includes:
  - 10 beloved Carnatic Ragas (Mayamalavagowla, Kalyani, Shankarabharanam, Mohanam,
    Hamsadhwani, Kharaharapriya, Todi, Kambhoji, Charukesi, Abheri)
  - Choose ANY root note (`sa="C4"`, `"D4"`, `"F#3"`, Hz, OR Carnatic Kattai like `"1.5 kattai"`, `"2 kattai"`, `"5 kattai"`)
  - Authentic 16-Swarasthana Carnatic notation (S, R1..R3, G1..G3, M1..M2, P, D1..D3, N1..N3)
  - Explicit Arohanam (ascending), Avarohanam (descending), Melakarta/Janya lineage, Jeeva Swaras
  - Creative Carnatic Gamaka Engine (continuous-phase Veena / Violin / Venu flute synthesis):
      * Kampita   — oscillating pitch wave between swarasthanas (the lifeblood of Todi, Kalyani, Shankarabharanam!)
      * Jaru      — swift slide (Ullasita) gliding cleanly into or away from a swara
      * Nokku     — stressed upper-neighbor touch landing firmly on the target swara
      * Sphurita  — crisp double-articulated bounce from the lower swara
      * Odukkal   — lyrical descending pull-off ornament

Quick Start:
    import carnatic_ragas as cr
    cr.list_ragas()
    cr.describe_raga("todi", sa="2 kattai")
    cr.render_raga_showcase("kalyani", sa="D4", instrument="veena", out_file="kalyani_D.wav")
"""

import os
import re
import shutil
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt

SR = 44100

# ------------------------------------------------------------------------------
# CARNATIC KATTAI (SHRUTI) + WESTERN ROOT PARSER
# 1 Kattai = C, 1.5 = C#, 2 = D, 2.5 = D#, 3 = E, 4 = F, 4.5 = F#, 5 = G, 5.5 = G#, 6 = A, 6.5 = A#, 7 = B
# ------------------------------------------------------------------------------
KATTAI_MAP = {
    "1": "C4", "1.5": "C#4", "2": "D4", "2.5": "D#4", "3": "E4",
    "4": "F4", "4.5": "F#4", "5": "G4", "5.5": "G#4", "6": "A4", "6.5": "A#4", "7": "B4",
}

_NOTE_SEMITONES = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3,
    "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8,
    "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}

def parse_shruti_hz(sa="D4"):
    """Accept Western note ('D4', 'C#4', 'G3'), Carnatic Kattai ('1.5 kattai', '2 kattai'), or Hz."""
    if isinstance(sa, (int, float)):
        return float(sa)
    s = str(sa).strip().lower()
    if "kattai" in s:
        num = s.replace("kattai", "").strip()
        if num not in KATTAI_MAP:
            raise ValueError(f"Unknown kattai '{sa}'. Valid values: {list(KATTAI_MAP.keys())}")
        s = KATTAI_MAP[num].upper()
    else:
        s = s.upper()
    m = re.match(r"^([A-G][#B]?)(-?\d)?$", s)
    if not m:
        raise ValueError(f"Unrecognized shruti '{sa}'. Try 'D4', 'C#4', '2 kattai', or a float Hz.")
    pc = _NOTE_SEMITONES[m.group(1)]
    octave = int(m.group(2)) if m.group(2) is not None else 4
    midi = (octave + 1) * 12 + pc
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


# ------------------------------------------------------------------------------
# 16 CARNATIC SWARASTHANAS (Just-Intonation Ratios)
# Enharmonic Vivadi pairs (R2=G1, R3=G2, D2=N1, D3=N2) map cleanly to their exact ratios.
# ------------------------------------------------------------------------------
CARNATIC_RATIOS = {
    "S":  1.0,
    "R1": 16 / 15,   # Shuddha Rishabham
    "R2": 9 / 8,     # Chatushruti Rishabham
    "G1": 9 / 8,     # Shuddha Gandharam
    "R3": 6 / 5,     # Shatshruti Rishabham
    "G2": 6 / 5,     # Sadharana Gandharam
    "G3": 5 / 4,     # Antara Gandharam
    "M1": 4 / 3,     # Shuddha Madhyamam
    "M2": 45 / 32,   # Prati Madhyamam
    "P":  3 / 2,     # Panchamam
    "D1": 8 / 5,     # Shuddha Dhaivatam
    "D2": 27 / 16,   # Chatushruti Dhaivatam
    "N1": 27 / 16,   # Shuddha Nishadam
    "D3": 9 / 5,     # Shatshruti Dhaivatam
    "N2": 9 / 5,     # Kaisiki Nishadam
    "N3": 15 / 8,    # Kakali Nishadam
}

def swara_to_hz(swara, sa_hz):
    """Convert Carnatic swara token ('S', 'R1', 'G2', \"S'\", 'N3.') to Hz."""
    s = swara.strip()
    mult = 1.0
    if s.endswith("'"):
        mult = 2.0
        s = s[:-1]
    elif s.endswith("."):
        mult = 0.5
        s = s[:-1]
    if s not in CARNATIC_RATIOS:
        raise ValueError(f"Unknown Carnatic swara '{swara}'")
    return sa_hz * CARNATIC_RATIOS[s] * mult


# ------------------------------------------------------------------------------
# 10 CLASSICAL CARNATIC RAGAS WITH AUTHENTIC GAMAKA SANCHARI
# Each sanchara entry: (swara, beats, gamaka_dict)
# Gamaka types:
#   {"type": "kampita",  "peak": "M1", "rate": 4.2, "depth": 0.75}  -> oscillates between swara & peak!
#   {"type": "jaru",     "from": "P"}                               -> swift slide into swara
#   {"type": "nokku",    "upper": "M1"}                             -> accented upper-swara strike down
#   {"type": "sphurita", "lower": "R2"}                             -> crisp double-note bounce
#   {"type": "odukkal",  "from": "D2", "dip": "M1"}                 -> graceful pull-off ornament
# ------------------------------------------------------------------------------
CARNATIC_RAGAS = {
    "mayamalavagowla": {
        "name": "Mayamalavagowla",
        "classification": "Melakarta #15 (Sampurna)",
        "jeeva_swaras": ["R1", "G3", "D1", "N3"],
        "mood": "Auspicious, symmetric, devotional (every Carnatic student's first raga; twin of Hindustani Bhairav!)",
        "arohanam":   ["S", "R1", "G3", "M1", "P", "D1", "N3", "S'"],
        "avarohanam": ["S'", "N3", "D1", "P", "M1", "G3", "R1", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R1", 1.3, {"type": "kampita", "peak": "G3", "rate": 3.8, "depth": 0.35}),
            ("G3", 1.1, {"type": "jaru", "from": "R1"}),
            ("M1", 1.1, {"type": "nokku", "upper": "P"}),
            ("P",  1.3, None),
            ("D1", 1.5, {"type": "kampita", "peak": "N3", "rate": 3.8, "depth": 0.35}),
            ("N3", 1.1, {"type": "jaru", "from": "D1"}),
            ("S'", 1.5, None),
            ("D1", 1.2, {"type": "odukkal", "from": "N3", "dip": "P"}),
            ("P",  1.0, None),
            ("G3", 1.2, {"type": "jaru", "from": "M1"}),
            ("R1", 1.4, {"type": "kampita", "peak": "G3", "rate": 3.6, "depth": 0.30}),
            ("S",  2.0, {"type": "jaru", "from": "R1"}),
        ],
    },
    "kalyani": {
        "name": "Kalyani (Mechakalyani)",
        "classification": "Melakarta #65 (Prati Madhyamam)",
        "jeeva_swaras": ["G3", "M2", "D2", "N3"],
        "mood": "Radiant, celebratory, majestic (Carnatic counterpart of Hindustani Yaman)",
        "arohanam":   ["S", "R2", "G3", "M2", "P", "D2", "N3", "S'"],
        "avarohanam": ["S'", "N3", "D2", "P", "M2", "G3", "R2", "S"],
        "sanchara": [
            ("N3.", 0.9, None),
            ("R2",  1.0, {"type": "sphurita", "lower": "S"}),
            ("G3",  1.6, {"type": "kampita", "peak": "M2", "rate": 4.4, "depth": 0.65}),
            ("M2",  1.1, {"type": "jaru", "from": "G3"}),
            ("D2",  1.4, {"type": "kampita", "peak": "N3", "rate": 4.2, "depth": 0.55}),
            ("N3",  1.3, {"type": "kampita", "peak": "S'", "rate": 4.5, "depth": 0.60}),
            ("S'",  1.5, None),
            ("D2",  1.1, {"type": "odukkal", "from": "N3", "dip": "P"}),
            ("P",   1.0, None),
            ("M2",  0.9, {"type": "nokku", "upper": "P"}),
            ("G3",  1.4, {"type": "kampita", "peak": "M2", "rate": 4.0, "depth": 0.55}),
            ("R2",  1.0, {"type": "jaru", "from": "G3"}),
            ("S",   2.0, None),
        ],
    },
    "shankarabharanam": {
        "name": "Dheera Shankarabharanam",
        "classification": "Melakarta #29 (Sampurna)",
        "jeeva_swaras": ["G3", "M1", "D2", "N3"],
        "mood": "Regal, expansive, luminous (shares the Western Major scale notes, transformed by lush gamakas!)",
        "arohanam":   ["S", "R2", "G3", "M1", "P", "D2", "N3", "S'"],
        "avarohanam": ["S'", "N3", "D2", "P", "M1", "G3", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R2", 1.0, {"type": "sphurita", "lower": "S"}),
            ("G3", 1.5, {"type": "kampita", "peak": "M1", "rate": 4.3, "depth": 0.72}),
            ("M1", 1.2, {"type": "nokku", "upper": "P"}),
            ("P",  1.3, None),
            ("D2", 1.3, {"type": "kampita", "peak": "N3", "rate": 4.0, "depth": 0.55}),
            ("N3", 1.4, {"type": "kampita", "peak": "S'", "rate": 4.6, "depth": 0.70}),
            ("S'", 1.6, None),
            ("P",  1.1, {"type": "jaru", "from": "D2"}),
            ("M1", 1.2, {"type": "kampita", "peak": "P", "rate": 4.0, "depth": 0.50}),
            ("G3", 1.3, {"type": "odukkal", "from": "M1", "dip": "R2"}),
            ("R2", 0.9, None),
            ("S",  2.0, {"type": "jaru", "from": "R2"}),
        ],
    },
    "mohanam": {
        "name": "Mohanam",
        "classification": "Janya of Melakarta #28 (Harikambhoji) — Audava",
        "jeeva_swaras": ["G3", "P", "D2"],
        "mood": "Pure, uplifting, sunlit pentatonic beauty (twin of Hindustani Bhupali)",
        "arohanam":   ["S", "R2", "G3", "P", "D2", "S'"],
        "avarohanam": ["S'", "D2", "P", "G3", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R2", 1.0, {"type": "sphurita", "lower": "S"}),
            ("G3", 1.5, {"type": "kampita", "peak": "P", "rate": 3.8, "depth": 0.35}),
            ("P",  1.3, {"type": "jaru", "from": "G3"}),
            ("D2", 1.5, {"type": "kampita", "peak": "S'", "rate": 4.0, "depth": 0.45}),
            ("S'", 1.5, {"type": "jaru", "from": "D2"}),
            ("D2", 1.1, {"type": "nokku", "upper": "S'"}),
            ("P",  1.2, {"type": "jaru", "from": "D2"}),
            ("G3", 1.3, {"type": "odukkal", "from": "P", "dip": "R2"}),
            ("R2", 0.9, None),
            ("S",  2.0, {"type": "jaru", "from": "R2"}),
        ],
    },
    "hamsadhwani": {
        "name": "Hamsadhwani",
        "classification": "Janya of Melakarta #29 (Shankarabharanam) — Audava",
        "jeeva_swaras": ["R2", "G3", "P", "N3"],
        "mood": "Sparkling, brisk, celebratory concert opener ('Vatapi Ganapatim Bhaje'!",
        "arohanam":   ["S", "R2", "G3", "P", "N3", "S'"],
        "avarohanam": ["S'", "N3", "P", "G3", "R2", "S"],
        "sanchara": [
            ("S",  0.9, None),
            ("R2", 1.0, {"type": "sphurita", "lower": "S"}),
            ("G3", 1.2, {"type": "nokku", "upper": "P"}),
            ("P",  1.2, {"type": "jaru", "from": "G3"}),
            ("N3", 1.4, {"type": "kampita", "peak": "S'", "rate": 4.8, "depth": 0.55}),
            ("S'", 1.4, None),
            ("N3", 1.0, {"type": "nokku", "upper": "S'"}),
            ("P",  1.1, {"type": "jaru", "from": "N3"}),
            ("G3", 1.0, {"type": "sphurita", "lower": "R2"}),
            ("R2", 1.1, {"type": "kampita", "peak": "G3", "rate": 4.2, "depth": 0.40}),
            ("S",  1.9, None),
        ],
    },
    "kharaharapriya": {
        "name": "Kharaharapriya",
        "classification": "Melakarta #22 (Sampurna)",
        "jeeva_swaras": ["R2", "G2", "M1", "D2", "N2"],
        "mood": "Deeply lyrical, soulful, devotional (shares Dorian mode notes, elevated by G2 & N2 kampita)",
        "arohanam":   ["S", "R2", "G2", "M1", "P", "D2", "N2", "S'"],
        "avarohanam": ["S'", "N2", "D2", "P", "M1", "G2", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R2", 1.1, None),
            ("G2", 1.6, {"type": "kampita", "peak": "M1", "rate": 4.2, "depth": 0.78}),
            ("M1", 1.2, {"type": "jaru", "from": "G2"}),
            ("P",  1.2, None),
            ("D2", 1.2, {"type": "nokku", "upper": "N2"}),
            ("N2", 1.6, {"type": "kampita", "peak": "S'", "rate": 4.3, "depth": 0.75}),
            ("S'", 1.5, None),
            ("D2", 1.1, {"type": "odukkal", "from": "N2", "dip": "P"}),
            ("P",  1.0, None),
            ("M1", 1.1, {"type": "jaru", "from": "P"}),
            ("G2", 1.5, {"type": "kampita", "peak": "M1", "rate": 4.0, "depth": 0.72}),
            ("R2", 1.0, {"type": "jaru", "from": "G2"}),
            ("S",  2.0, None),
        ],
    },
    "todi": {
        "name": "Todi (Hanumatodi)",
        "classification": "Melakarta #8 (Sampurna)",
        "jeeva_swaras": ["R1", "G2", "D1", "N2"],
        "mood": "Profound, royal pathos — defined by wide, weeping Kampita oscillations on G2 and D1!",
        "arohanam":   ["S", "R1", "G2", "M1", "P", "D1", "N2", "S'"],
        "avarohanam": ["S'", "N2", "D1", "P", "M1", "G2", "R1", "S"],
        "sanchara": [
            ("S",  1.1, None),
            ("R1", 1.4, {"type": "kampita", "peak": "G2", "rate": 3.6, "depth": 0.45}),
            ("G2", 2.0, {"type": "kampita", "peak": "M1", "rate": 4.0, "depth": 0.88}),  # Signature Todi G2!
            ("M1", 1.2, {"type": "jaru", "from": "G2"}),
            ("D1", 2.0, {"type": "kampita", "peak": "N2", "rate": 3.8, "depth": 0.85}),  # Signature Todi D1!
            ("N2", 1.4, {"type": "kampita", "peak": "S'", "rate": 4.2, "depth": 0.65}),
            ("S'", 1.5, None),
            ("D1", 1.5, {"type": "kampita", "peak": "N2", "rate": 3.8, "depth": 0.78}),
            ("P",  1.0, {"type": "jaru", "from": "D1"}),
            ("M1", 1.1, None),
            ("G2", 1.8, {"type": "kampita", "peak": "M1", "rate": 3.9, "depth": 0.82}),
            ("R1", 1.2, {"type": "jaru", "from": "G2"}),
            ("S",  2.2, {"type": "jaru", "from": "R1"}),
        ],
    },
    "kambhoji": {
        "name": "Kambhoji",
        "classification": "Janya of Melakarta #28 (Harikambhoji) — Shadava-Sampurna",
        "jeeva_swaras": ["G3", "M1", "P", "D2"],
        "mood": "Grand, courtly, jubilant (omits N2 on the way up, glides smoothly through N2 on the way down!)",
        "arohanam":   ["S", "R2", "G3", "M1", "P", "D2", "S'"],
        "avarohanam": ["S'", "N2", "D2", "P", "M1", "G3", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R2", 1.0, None),
            ("G3", 1.4, {"type": "kampita", "peak": "M1", "rate": 4.2, "depth": 0.62}),
            ("M1", 1.1, None),
            ("P",  1.4, {"type": "nokku", "upper": "D2"}),
            ("D2", 1.5, {"type": "kampita", "peak": "S'", "rate": 4.0, "depth": 0.50}),
            ("S'", 1.5, {"type": "jaru", "from": "D2"}),
            ("N2", 1.1, {"type": "nokku", "upper": "S'"}),
            ("D2", 1.2, {"type": "odukkal", "from": "N2", "dip": "P"}),
            ("P",  1.2, None),
            ("M1", 1.0, {"type": "jaru", "from": "P"}),
            ("G3", 1.3, {"type": "kampita", "peak": "M1", "rate": 4.0, "depth": 0.55}),
            ("R2", 0.9, None),
            ("S",  2.0, {"type": "jaru", "from": "R2"}),
        ],
    },
    "charukesi": {
        "name": "Charukesi",
        "classification": "Melakarta #26 (Sampurna)",
        "jeeva_swaras": ["G3", "M1", "D1", "N2"],
        "mood": "Hauntingly bittersweet — bright Major lower half (R2 G3 M1) collides with aching minor upper half (D1 N2)!",
        "arohanam":   ["S", "R2", "G3", "M1", "P", "D1", "N2", "S'"],
        "avarohanam": ["S'", "N2", "D1", "P", "M1", "G3", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("R2", 0.9, None),
            ("G3", 1.4, {"type": "kampita", "peak": "M1", "rate": 4.1, "depth": 0.55}),
            ("M1", 1.1, None),
            ("P",  1.3, None),
            ("D1", 1.8, {"type": "kampita", "peak": "N2", "rate": 3.7, "depth": 0.72}),
            ("N2", 1.4, {"type": "kampita", "peak": "S'", "rate": 4.2, "depth": 0.55}),
            ("S'", 1.5, None),
            ("D1", 1.4, {"type": "jaru", "from": "N2"}),
            ("P",  1.1, None),
            ("M1", 1.1, {"type": "nokku", "upper": "P"}),
            ("G3", 1.3, {"type": "odukkal", "from": "M1", "dip": "R2"}),
            ("R2", 1.0, None),
            ("S",  2.0, None),
        ],
    },
    "abheri": {
        "name": "Abheri",
        "classification": "Janya of Melakarta #22 (Kharaharapriya) — Audava-Sampurna",
        "jeeva_swaras": ["G2", "M1", "P", "N2"],
        "mood": "Enchanting, romantic, beloved ('Nagumomu Ganaleni'; Carnatic sibling of Hindustani Bhimpalasi!)",
        "arohanam":   ["S", "G2", "M1", "P", "N2", "S'"],
        "avarohanam": ["S'", "N2", "D2", "P", "M1", "G2", "R2", "S"],
        "sanchara": [
            ("S",  1.0, None),
            ("G2", 1.5, {"type": "kampita", "peak": "M1", "rate": 4.2, "depth": 0.70}),
            ("M1", 1.2, {"type": "jaru", "from": "G2"}),
            ("P",  1.3, None),
            ("N2", 1.5, {"type": "kampita", "peak": "S'", "rate": 4.4, "depth": 0.65}),
            ("S'", 1.5, None),
            ("N2", 1.0, {"type": "nokku", "upper": "S'"}),
            ("D2", 1.0, {"type": "jaru", "from": "N2"}),
            ("P",  1.2, None),
            ("M1", 1.1, {"type": "odukkal", "from": "P", "dip": "G2"}),
            ("G2", 1.4, {"type": "kampita", "peak": "M1", "rate": 4.0, "depth": 0.68}),
            ("R2", 0.9, {"type": "jaru", "from": "G2"}),
            ("S",  2.0, None),
        ],
    },
}


# ==============================================================================
# CARNATIC GAMAKA & INSTRUMENT SYNTHESIS ENGINE (VEENA, VIOLIN, VENU FLUTE)
# ==============================================================================
def _lowpass(sig, cutoff, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, min(nyq - 50.0, cutoff) / nyq, btype="low")
    return filtfilt(b, a, sig)


def _synth_tambura(total_samples, sa_hz, level=0.040):
    freqs = [sa_hz * 0.75, sa_hz * 0.5, sa_hz * 0.5008, sa_hz * 0.25]
    drone = np.zeros(total_samples)
    pluck_interval = 1.05
    for idx in range(int(total_samples / (SR * pluck_interval)) + 1):
        start = int(idx * pluck_interval * SR)
        f = freqs[idx % 4]
        dur = min(3.6, (total_samples - start) / SR)
        if dur <= 0.05:
            break
        lt = np.linspace(0, dur, int(dur * SR), endpoint=False)
        s = np.zeros_like(lt)
        for h in range(1, 9):
            wobble = 1.0 + 0.12 * np.sin(2 * np.pi * (0.45 + 0.08 * h) * lt)
            s += (1.0 / (h ** 1.18)) * wobble * np.sin(2 * np.pi * f * h * lt)
        env = (1 - np.exp(-lt * 16)) * np.exp(-lt * 0.88)
        seg = s * env * level
        drone[start:start + len(seg)] += seg
    return _lowpass(drone, 2500)


def _render_carnatic_timbre(freq_curve, instrument="veena", amp=0.65):
    """Synthesize continuous pitch contour in Saraswati Veena, Carnatic Violin, or Venu (flute)."""
    n = len(freq_curve)
    t = np.linspace(0, n / SR, n, endpoint=False)
    phase = 2.0 * np.pi * np.cumsum(freq_curve) / SR

    if instrument == "violin":
        # Expressive Carnatic bowed violin — crisp harmonics, seamless legato
        sig = (
            0.90 * np.sin(phase)
            + 0.65 * np.sin(2 * phase + 0.2)
            + 0.44 * np.sin(3 * phase)
            + 0.28 * np.sin(4 * phase)
            + 0.16 * np.sin(5 * phase)
            + 0.09 * np.sin(6 * phase)
        )
        env = (1 - np.exp(-t * 20)) * np.exp(-t * 0.15)
        rel_n = min(int(0.05 * SR), n // 3)
        if rel_n > 1:
            env[-rel_n:] *= np.linspace(1.0, 0.0, rel_n)
        return _lowpass(sig * env, 3600) * amp * 0.42

    elif instrument == "venu":
        # Carnatic bamboo flute — bright, articulate, breathy
        sig = (
            1.00 * np.sin(phase)
            + 0.36 * np.sin(2 * phase)
            + 0.15 * np.sin(3 * phase)
            + 0.06 * np.sin(4 * phase)
        )
        breath = _lowpass(np.random.randn(n), 2500) * 0.022
        env = (1 - np.exp(-t * 24))
        rel_n = min(int(0.05 * SR), n // 3)
        if rel_n > 1:
            env[-rel_n:] *= np.linspace(1.0, 0.0, rel_n)
        return (sig + breath) * env * amp * 0.54

    else:  # "veena" (default: warm resonant plucked Saraswati Veena with brassy bridge shimmer)
        sig = np.zeros(n)
        weights = [0.85, 0.92, 0.64, 0.46, 0.32, 0.22, 0.14, 0.09]
        for h, w in enumerate(weights, start=1):
            shimmer = 1.0 + 0.16 * np.sin(2 * np.pi * (1.5 + 0.35 * h) * t)
            sig += w * shimmer * np.sin(h * phase) * np.exp(-t * (0.70 + 0.25 * h))
        env = 1 - np.exp(-t * 320)
        rel_n = min(int(0.045 * SR), n // 4)
        if rel_n > 1:
            env[-rel_n:] *= np.linspace(1.0, 0.0, rel_n)
        return _lowpass(sig * env, 3900) * amp * 0.46


def _build_gamaka_contour(swara, dur_sec, sa_hz, gamaka=None):
    """Generate instantaneous pitch contour f(t) implementing Carnatic gamakas."""
    n = max(100, int(SR * dur_sec))
    t = np.linspace(0, dur_sec, n, endpoint=False)
    base_hz = swara_to_hz(swara, sa_hz)

    if not gamaka:
        return np.full(n, base_hz)

    gtype = gamaka.get("type", "").lower()

    if gtype == "kampita":
        # Authentic Carnatic Kampita: continuous wave oscillation between base swara and upper neighbor!
        peak_hz = swara_to_hz(gamaka["peak"], sa_hz)
        rate = gamaka.get("rate", 4.2)
        depth = gamaka.get("depth", 0.70)
        log_b, log_p = np.log2(base_hz), np.log2(peak_hz)
        # Raised-cosine oscillation starting cleanly from base, blooming into full wave
        wave = 0.5 * (1.0 - np.cos(2.0 * np.pi * rate * t))
        shape = np.minimum(1.0, t / 0.08) * np.minimum(1.0, (dur_sec - t) / 0.10)
        log_f = log_b + depth * (log_p - log_b) * wave * np.clip(shape, 0.0, 1.0)
        return 2.0 ** log_f

    elif gtype == "jaru":
        # Swift Ullasita / Jaru glide from previous swara into base
        start_hz = swara_to_hz(gamaka["from"], sa_hz)
        gn = max(10, int(n * 0.28))
        sc = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0, 1, gn)))
        contour = np.full(n, base_hz)
        contour[:gn] = 2.0 ** (np.log2(start_hz) + (np.log2(base_hz) - np.log2(start_hz)) * sc)
        return contour

    elif gtype == "nokku":
        # Accented pull from upper neighbor snapping firmly onto base swara
        up_hz = swara_to_hz(gamaka["upper"], sa_hz)
        nn = min(int(SR * 0.085), n // 3)
        contour = np.full(n, base_hz)
        decay = np.exp(-np.linspace(0, 5.5, nn))
        contour[:nn] = 2.0 ** (np.log2(base_hz) + (np.log2(up_hz) - np.log2(base_hz)) * decay)
        return contour

    elif gtype == "sphurita":
        # Crisp double-struck bounce dipping to lower swara in the middle
        low_hz = swara_to_hz(gamaka["lower"], sa_hz)
        contour = np.full(n, base_hz)
        mid = int(n * 0.42)
        dip_w = min(int(SR * 0.045), n // 6)
        if dip_w > 4 and mid + dip_w < n:
            bump = np.sin(np.pi * np.linspace(0, 1, dip_w))
            contour[mid:mid + dip_w] = 2.0 ** (np.log2(base_hz) + (np.log2(low_hz) - np.log2(base_hz)) * bump)
        return contour

    elif gtype == "odukkal":
        # Graceful descending pull-off: enters from `from`, holds base, dips swiftly toward `dip` at tail
        from_hz = swara_to_hz(gamaka["from"], sa_hz)
        dip_hz = swara_to_hz(gamaka["dip"], sa_hz)
        contour = np.full(n, base_hz)
        in_n = min(int(SR * 0.075), n // 4)
        out_n = min(int(SR * 0.090), n // 4)
        contour[:in_n] = 2.0 ** np.linspace(np.log2(from_hz), np.log2(base_hz), in_n)
        contour[-out_n:] = 2.0 ** np.linspace(np.log2(base_hz), np.log2(dip_hz), out_n)
        return contour

    return np.full(n, base_hz)


def _concat_smooth(segments, xfade_ms=20):
    if not segments:
        return np.zeros(int(SR * 0.5))
    xf = int(SR * xfade_ms / 1000.0)
    out = segments[0].copy()
    for seg in segments[1:]:
        ov = min(xf, len(out) // 3, len(seg) // 3)
        if ov > 1:
            out[-ov:] = out[-ov:] * np.linspace(1.0, 0.0, ov) + seg[:ov] * np.linspace(0.0, 1.0, ov)
            out = np.concatenate([out, seg[ov:]])
        else:
            out = np.concatenate([out, seg])
    return out


def render_raga_showcase(raga_key, sa="D4", bpm=96, instrument="veena",
                         include_sanchara=True, add_drone=True,
                         out_file=None, export_mp3=False):
    """
    Render a full Carnatic Raga showcase in any root/kattai:
      1. Arohanam (ascending) with Jaru connectivity
      2. Avarohanam (descending)
      3. Expressive Gamaka Sanchara (Kampita, Jaru, Nokku, Sphurita, Odukkal!)
    """
    key = raga_key.lower()
    if key not in CARNATIC_RAGAS:
        raise ValueError(f"Unknown Carnatic raga '{raga_key}'. Available: {list(CARNATIC_RAGAS.keys())}")
    r = CARNATIC_RAGAS[key]
    sa_hz = parse_shruti_hz(sa)
    beat_sec = 60.0 / bpm

    segments = []
    # 1. Arohanam
    prev = None
    for idx, sw in enumerate(r["arohanam"]):
        dur = beat_sec * (1.2 if idx == len(r["arohanam"]) - 1 else 0.68)
        g = {"type": "jaru", "from": prev} if prev else None
        fc = _build_gamaka_contour(sw, dur, sa_hz, g)
        segments.append(_render_carnatic_timbre(fc, instrument=instrument))
        prev = sw

    segments.append(np.zeros(int(SR * 0.20)))

    # 2. Avarohanam
    prev = None
    for idx, sw in enumerate(r["avarohanam"]):
        dur = beat_sec * (1.3 if idx == len(r["avarohanam"]) - 1 else 0.68)
        g = {"type": "jaru", "from": prev} if prev else None
        fc = _build_gamaka_contour(sw, dur, sa_hz, g)
        segments.append(_render_carnatic_timbre(fc, instrument=instrument))
        prev = sw

    # 3. Expressive Gamaka Sanchara
    if include_sanchara and r.get("sanchara"):
        segments.append(np.zeros(int(SR * 0.42)))
        for sw, beats, gam in r["sanchara"]:
            fc = _build_gamaka_contour(sw, beat_sec * beats, sa_hz, gam)
            segments.append(_render_carnatic_timbre(fc, instrument=instrument))

    melody = _concat_smooth(segments, xfade_ms=22)
    total = len(melody) + int(SR * 1.1)
    mix = np.zeros(total)
    mix[:len(melody)] = melody

    if add_drone:
        mix += _synth_tambura(total, sa_hz)

    fade = min(int(SR * 0.75), total)
    mix[-fade:] *= np.linspace(1.0, 0.0, fade)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = np.tanh((mix / peak) * 1.12) * 0.90

    safe_sa = str(sa).replace("#", "sharp").replace(" ", "_")
    out = out_file or f"carnatic_{key}_{safe_sa}_{instrument}.wav"
    wavfile.write(out, SR, (mix * 32767).astype(np.int16))

    if export_mp3 and shutil.which("ffmpeg"):
        mp3_file = os.path.splitext(out)[0] + ".mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", out, "-b:a", "192k", mp3_file],
            check=False,
        )
        return mp3_file
    return out


def list_ragas():
    """Print a table of all 10 Carnatic Ragas."""
    print(f"{'Key':<18} {'Name':<26} {'Classification'}")
    print("-" * 92)
    for k, v in CARNATIC_RAGAS.items():
        print(f"{k:<18} {v['name']:<26} {v['classification']}")


def describe_raga(raga_key, sa="D4"):
    """Print Arohanam, Avarohanam, Jeeva Swaras, and exact Hz frequencies for your chosen root/kattai."""
    key = raga_key.lower()
    r = CARNATIC_RAGAS[key]
    sa_hz = parse_shruti_hz(sa)
    print(f"=== {r['name']} | Shruti Sa = {sa} ({sa_hz:.2f} Hz) ===")
    print(f"Lineage:      {r['classification']}")
    print(f"Jeeva Swaras: {', '.join(r['jeeva_swaras'])}")
    print(f"Mood:         {r['mood']}")
    print(f"Arohanam:     {' '.join(r['arohanam'])}")
    print(f"Avarohanam:   {' '.join(r['avarohanam'])}")
    freqs = [f"{sw}:{swara_to_hz(sw, sa_hz):.1f}Hz" for sw in r["arohanam"]]
    print("Swara Hz:     " + ", ".join(freqs))


if __name__ == "__main__":
    list_ragas()
    print()
    describe_raga("todi", sa="2 kattai")
