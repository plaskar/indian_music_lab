"""
hindustani_ragas.py — 10 Classical Hindustani Ragas with Root Selection, Meend & Andolan
========================================================================================
Includes:
  - 10 foundational Hindustani Ragas (Yaman, Bhairav, Bhupali, Malkauns, Darbari Kanada,
    Bhimpalasi, Bageshri, Desh, Marwa, Bhairavi)
  - Choose ANY root note (`sa="C#4"`, `"C4"`, `"D3"`, `"G#3"`, or raw Hz like `277.18`)
  - True 22-Shruti Just-Intonation microtonal ratios (with optional 12-TET toggle)
  - Explicit Arohana (ascending), Avarohana (descending), Vadi/Samvadi, Thaat, Prahar, Pakad
  - Creative Hindustani Ornament Engine (continuous-phase synthesis):
      * Meend    — smooth pitch glide between two swars (e.g., G ~> R, P ~> g)
      * Andolan  — slow, meditative microtonal oscillation (Darbari Ga/Dha, Bhairav r/d)
      * Kan-Swar — delicate grace-note touch from an upper/lower neighbor before landing
      * Murki    — rapid 3-note classical turn
  - 3 selectable melodic timbres ("bansuri", "sitar", "sarangi") + 4-string Tanpura drone

Quick Start:
    import hindustani_ragas as hr
    hr.list_ragas()
    hr.describe_raga("darbari_kanada", sa="C#4")
    hr.render_raga_showcase("yaman", sa="D4", instrument="bansuri", out_file="yaman_D.wav")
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
# ROOT NOTE PARSER ("C#4", "Db3", "A3", or float Hz)
# ------------------------------------------------------------------------------
_NOTE_SEMITONES = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3,
    "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8,
    "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}

def parse_root_hz(sa="C#4"):
    """Convert a root note name ('C#4', 'D3', 'F4') or numeric Hz into frequency in Hz."""
    if isinstance(sa, (int, float)):
        return float(sa)
    s = str(sa).strip().upper()
    m = re.match(r"^([A-G][#B]?)(-?\d)?$", s)
    if not m:
        raise ValueError(f"Unrecognized root note '{sa}'. Try 'C4', 'C#4', 'D3', or a float Hz.")
    pc = _NOTE_SEMITONES[m.group(1)]
    octave = int(m.group(2)) if m.group(2) is not None else 4
    midi = (octave + 1) * 12 + pc
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


# ------------------------------------------------------------------------------
# SWAR RATIOS (Just Intonation / 22-Shruti + 12-TET fallback)
# Notation:
#   S = Shadja, r = komal Re, R = shuddha Re, g = komal Ga, G = shuddha Ga,
#   m = shuddha Ma, M = tivra Ma, P = Pancham, d = komal Dha, D = shuddha Dha,
#   n = komal Ni, N = shuddha Ni.
#   Octave suffixes: '.' = Mandra (lower, x0.5), '' = Madhya (x1.0), "'" = Taar (upper, x2.0)
#   Extra microtonal flavors: 'r_low' (atikomal Re), 'g_low' (Darbari atikomal Ga),
#   'd_low' (atikomal Dha), 'M_high' (bright Yaman tivra Ma).
# ------------------------------------------------------------------------------
JUST_RATIOS = {
    "S": 1.0,
    "r_low": 256 / 243,  # ~90 cents (Pythagorean limma / atikomal Re)
    "r": 16 / 15,        # ~112 cents (komal Re)
    "R": 9 / 8,          # ~204 cents (shuddha Re)
    "g_low": 32 / 27,    # ~294 cents (Darbari atikomal Ga!)
    "g": 6 / 5,          # ~316 cents (komal Ga)
    "G": 5 / 4,          # ~386 cents (shuddha Ga)
    "m": 4 / 3,          # ~498 cents (shuddha Ma)
    "M": 45 / 32,        # ~590 cents (tivra Ma)
    "M_high": 729 / 512, # ~612 cents (bright Kalyan tivra Ma)
    "P": 3 / 2,          # ~702 cents (Pancham)
    "d_low": 128 / 81,   # ~792 cents (atikomal Dha)
    "d": 8 / 5,          # ~814 cents (komal Dha)
    "D": 27 / 16,        # ~906 cents (shuddha Dha)
    "n": 9 / 5,          # ~1018 cents (komal Ni)
    "n_low": 16 / 9,     # ~996 cents (komal Ni lower shruti)
    "N": 15 / 8,         # ~1088 cents (shuddha Ni)
}

ET_SEMITONES = {
    "S": 0, "r_low": 1, "r": 1, "R": 2, "g_low": 3, "g": 3, "G": 4,
    "m": 5, "M": 6, "M_high": 6, "P": 7, "d_low": 8, "d": 8, "D": 9,
    "n_low": 10, "n": 10, "N": 11,
}

def swar_to_hz(swar, sa_hz, just_intonation=True, overrides=None):
    """Convert swar token like 'g', \"S'\", 'N.' into exact Hz relative to sa_hz."""
    s = swar.strip()
    oct_mult = 1.0
    if s.endswith("'"):
        oct_mult = 2.0
        s = s[:-1]
    elif s.endswith("."):
        oct_mult = 0.5
        s = s[:-1]
    if overrides and s in overrides:
        s = overrides[s]
    if just_intonation:
        if s not in JUST_RATIOS:
            raise ValueError(f"Unknown Hindustani swar '{swar}'")
        return sa_hz * JUST_RATIOS[s] * oct_mult
    return sa_hz * (2.0 ** (ET_SEMITONES[s] / 12.0)) * oct_mult


# ------------------------------------------------------------------------------
# 10 CLASSICAL HINDUSTANI RAGAS
# Each raga includes:
#   - arohana, avarohana, pakad
#   - vadi, samvadi, thaat, prahar (time), rasa (mood)
#   - shruti_overrides: subtle microtonal tuning nuances per raga
#   - chalan: expressive scripted phrase using tuples:
#       (swar, beats, ornament_dict)
#       ornament types:
#         {"type": "meend", "from": "P", "curve": 1.6}
#         {"type": "andolan", "cents": 38, "rate": 2.4}
#         {"type": "kan", "grace": "P"}
#         {"type": "murki", "notes": ["P", "M", "G"]}
# ------------------------------------------------------------------------------
HINDUSTANI_RAGAS = {
    "yaman": {
        "name": "Raga Yaman (Kalyan)",
        "thaat": "Kalyan",
        "prahar": "First quarter of night (6 PM – 9 PM)",
        "vadi": "G",
        "samvadi": "N",
        "rasa": "Serene, luminous, devotional evening grandeur",
        "shruti_overrides": {"M": "M_high"},
        "arohana":   ["N.", "R", "G", "M", "D", "N", "S'"],
        "avarohana": ["S'", "N", "D", "P", "M", "G", "R", "S"],
        "pakad":     ["N.", "R", "G", "R", "G", "M", "P", "R", "G", "R", "S"],
        "chalan": [
            ("N.", 1.2, {"type": "meend", "from": "S"}),
            ("R",  1.0, {"type": "kan", "grace": "G"}),
            ("G",  1.8, {"type": "andolan", "cents": 18, "rate": 2.2}),
            ("M",  1.2, {"type": "meend", "from": "G"}),
            ("D",  1.2, {"type": "kan", "grace": "N"}),
            ("N",  1.2, {"type": "meend", "from": "D"}),
            ("S'", 1.8, None),
            ("N",  0.9, {"type": "murki", "notes": ["S'", "N", "D"]}),
            ("P",  1.4, {"type": "meend", "from": "D"}),
            ("M",  0.8, None),
            ("G",  1.3, {"type": "meend", "from": "M"}),
            ("R",  1.0, {"type": "meend", "from": "G"}),
            ("S",  2.2, {"type": "meend", "from": "R"}),
        ],
    },
    "bhairav": {
        "name": "Raga Bhairav",
        "thaat": "Bhairav",
        "prahar": "Early morning / dawn (4 AM – 7 AM)",
        "vadi": "d",
        "samvadi": "r",
        "rasa": "Awe-inspiring, meditative dawn solemnity (cousin of Flamenco Phrygian Dominant!)",
        "shruti_overrides": {"r": "r_low", "d": "d_low"},
        "arohana":   ["S", "r", "G", "m", "P", "d", "N", "S'"],
        "avarohana": ["S'", "N", "d", "P", "m", "G", "r", "S"],
        "pakad":     ["S", "G", "m", "P", "d", "P", "G", "m", "r", "S"],
        "chalan": [
            ("S",  1.3, None),
            ("G",  1.1, {"type": "meend", "from": "r"}),
            ("m",  1.0, None),
            ("P",  1.2, None),
            ("d",  2.0, {"type": "andolan", "cents": 42, "rate": 2.1}),
            ("P",  1.1, {"type": "meend", "from": "d"}),
            ("G",  1.0, {"type": "kan", "grace": "m"}),
            ("m",  1.0, None),
            ("r",  2.0, {"type": "andolan", "cents": 40, "rate": 2.0}),
            ("S",  2.2, {"type": "meend", "from": "r"}),
        ],
    },
    "bhupali": {
        "name": "Raga Bhupali (Bhoop)",
        "thaat": "Kalyan",
        "prahar": "Early night (6 PM – 9 PM)",
        "vadi": "G",
        "samvadi": "D",
        "rasa": "Pure, tranquil, open pentatonic joy (matches Carnatic Mohanam)",
        "shruti_overrides": {},
        "arohana":   ["S", "R", "G", "P", "D", "S'"],
        "avarohana": ["S'", "D", "P", "G", "R", "S"],
        "pakad":     ["G", "R", "S", "D.", "S", "R", "G", "P", "G", "D", "P", "G", "R", "S"],
        "chalan": [
            ("S",  1.1, None),
            ("R",  0.9, None),
            ("G",  1.6, {"type": "meend", "from": "R"}),
            ("P",  1.4, {"type": "meend", "from": "G"}),
            ("D",  1.2, {"type": "kan", "grace": "S'"}),
            ("S'", 1.6, {"type": "meend", "from": "D"}),
            ("D",  1.0, {"type": "meend", "from": "S'"}),
            ("P",  1.3, {"type": "meend", "from": "D"}),
            ("G",  1.3, {"type": "meend", "from": "P"}),
            ("R",  1.0, {"type": "meend", "from": "G"}),
            ("S",  2.2, {"type": "meend", "from": "R"}),
        ],
    },
    "malkauns": {
        "name": "Raga Malkauns",
        "thaat": "Bhairavi",
        "prahar": "Deep midnight (12 AM – 3 AM)",
        "vadi": "m",
        "samvadi": "S",
        "rasa": "Profound, mysterious, heroic midnight stillness (no Re, no Pa!)",
        "shruti_overrides": {"g": "g_low", "d": "d_low", "n": "n_low"},
        "arohana":   ["n.", "S", "g", "m", "d", "n", "S'"],
        "avarohana": ["S'", "n", "d", "m", "g", "S"],
        "pakad":     ["m", "g", "m", "d", "n", "d", "m", "g", "S"],
        "chalan": [
            ("n.", 1.2, {"type": "meend", "from": "S"}),
            ("S",  1.3, None),
            ("g",  1.6, {"type": "andolan", "cents": 34, "rate": 1.9}),
            ("m",  1.8, {"type": "meend", "from": "g"}),
            ("d",  1.5, {"type": "andolan", "cents": 32, "rate": 2.0}),
            ("n",  1.1, {"type": "meend", "from": "d"}),
            ("S'", 1.7, None),
            ("d",  1.4, {"type": "meend", "from": "n"}),
            ("m",  1.6, {"type": "meend", "from": "d"}),
            ("g",  1.4, {"type": "meend", "from": "m"}),
            ("S",  2.4, {"type": "meend", "from": "g"}),
        ],
    },
    "darbari_kanada": {
        "name": "Raga Darbari Kanada",
        "thaat": "Asavari",
        "prahar": "Late night (12 AM – 3 AM)",
        "vadi": "R",
        "samvadi": "P",
        "rasa": "Imperial, grave, deeply contemplative (famed for slow, heavy andolan on komal Ga)",
        "shruti_overrides": {"g": "g_low", "d": "d_low", "n": "n_low"},
        "arohana":   ["n.", "S", "R", "g", "m", "P", "d", "n", "S'"],
        "avarohana": ["S'", "d", "n", "P", "m", "P", "g", "m", "R", "S"],
        "pakad":     ["g", "m", "R", "S", "d.", "n.", "R", "S"],
        "chalan": [
            ("S",  1.2, None),
            ("R",  1.3, None),
            ("g",  2.4, {"type": "andolan", "cents": 52, "rate": 1.6}),  # Iconic Darbari Ga andolan!
            ("m",  1.0, {"type": "meend", "from": "g"}),
            ("R",  1.4, {"type": "meend", "from": "m"}),
            ("P",  1.4, {"type": "meend", "from": "m"}),
            ("d",  2.2, {"type": "andolan", "cents": 46, "rate": 1.7}),
            ("n",  1.0, {"type": "kan", "grace": "S'"}),
            ("P",  1.4, {"type": "meend", "from": "n"}),
            ("g",  2.0, {"type": "andolan", "cents": 48, "rate": 1.6}),
            ("R",  1.2, {"type": "meend", "from": "m"}),
            ("S",  2.4, {"type": "meend", "from": "R"}),
        ],
    },
    "bhimpalasi": {
        "name": "Raga Bhimpalasi",
        "thaat": "Kafi",
        "prahar": "Late afternoon (1 PM – 4 PM)",
        "vadi": "m",
        "samvadi": "S",
        "rasa": "Bittersweet afternoon longing and tenderness (5 notes up, 7 notes down)",
        "shruti_overrides": {},
        "arohana":   ["n.", "S", "g", "m", "P", "n", "S'"],
        "avarohana": ["S'", "n", "D", "P", "m", "g", "R", "S"],
        "pakad":     ["n.", "S", "m", "g", "P", "m", "g", "m", "g", "R", "S"],
        "chalan": [
            ("n.", 1.0, None),
            ("S",  1.1, None),
            ("g",  1.3, {"type": "meend", "from": "S"}),
            ("m",  1.7, {"type": "meend", "from": "g"}),
            ("P",  1.2, None),
            ("n",  1.2, {"type": "meend", "from": "P"}),
            ("S'", 1.5, None),
            ("D",  1.1, {"type": "meend", "from": "n"}),
            ("P",  1.1, {"type": "murki", "notes": ["D", "P", "m"]}),
            ("m",  1.4, None),
            ("g",  1.3, {"type": "meend", "from": "m"}),
            ("R",  0.9, {"type": "meend", "from": "g"}),
            ("S",  2.2, {"type": "meend", "from": "R"}),
        ],
    },
    "bageshri": {
        "name": "Raga Bageshri",
        "thaat": "Kafi",
        "prahar": "Mid-night (9 PM – 12 AM)",
        "vadi": "m",
        "samvadi": "S",
        "rasa": "Romantic, soulful nocturnal yearning (signature glide from Dha straight down to Ma)",
        "shruti_overrides": {},
        "arohana":   ["n.", "S", "g", "m", "D", "n", "S'"],
        "avarohana": ["S'", "n", "D", "m", "P", "D", "g", "m", "g", "R", "S"],
        "pakad":     ["D.", "n.", "S", "m", "D", "n", "D", "m", "g", "R", "S"],
        "chalan": [
            ("D.", 1.0, None),
            ("n.", 1.0, None),
            ("S",  1.2, None),
            ("m",  1.6, {"type": "meend", "from": "g"}),
            ("D",  1.5, {"type": "meend", "from": "m"}),
            ("n",  1.1, {"type": "kan", "grace": "S'"}),
            ("D",  1.2, {"type": "meend", "from": "n"}),
            ("m",  1.8, {"type": "meend", "from": "D"}),  # Iconic Bageshri D->m meend!
            ("g",  1.3, {"type": "andolan", "cents": 24, "rate": 2.4}),
            ("R",  0.9, {"type": "meend", "from": "g"}),
            ("S",  2.2, {"type": "meend", "from": "R"}),
        ],
    },
    "desh": {
        "name": "Raga Desh",
        "thaat": "Khamaj",
        "prahar": "Late evening / Monsoon season",
        "vadi": "R",
        "samvadi": "P",
        "rasa": "Playful, patriotic, monsoon rain romance (shuddha Ni ascending, komal ni descending!)",
        "shruti_overrides": {},
        "arohana":   ["S", "R", "m", "P", "N", "S'"],
        "avarohana": ["S'", "n", "D", "P", "m", "G", "R", "G", "N.", "S"],
        "pakad":     ["R", "m", "P", "n", "D", "P", "m", "G", "R", "G", "N.", "S"],
        "chalan": [
            ("S",  1.0, None),
            ("R",  1.2, None),
            ("m",  1.1, {"type": "meend", "from": "R"}),
            ("P",  1.4, None),
            ("N",  1.1, {"type": "meend", "from": "P"}),
            ("S'", 1.4, None),
            ("n",  1.2, {"type": "kan", "grace": "S'"}),
            ("D",  1.0, {"type": "meend", "from": "n"}),
            ("P",  1.2, {"type": "murki", "notes": ["D", "P", "m"]}),
            ("G",  1.1, {"type": "meend", "from": "m"}),
            ("R",  1.3, None),
            ("N.", 0.9, {"type": "meend", "from": "G"}),
            ("S",  2.0, {"type": "meend", "from": "N."}),
        ],
    },
    "marwa": {
        "name": "Raga Marwa",
        "thaat": "Marwa",
        "prahar": "Sunset / Dusk (4 PM – 7 PM)",
        "vadi": "r",
        "samvadi": "D",
        "rasa": "Restless, haunting twilight tension (no Pa; hovers dramatically over Re and Dha, avoiding Sa!)",
        "shruti_overrides": {"r": "r_low", "M": "M_high"},
        "arohana":   ["N.", "r", "G", "M", "D", "N", "r'", "S'"],
        "avarohana": ["S'", "N", "D", "M", "G", "r", "S"],
        "pakad":     ["D", "M", "G", "r", "G", "M", "D", "r", "S"],
        "chalan": [
            ("N.", 1.1, None),
            ("r",  1.8, {"type": "andolan", "cents": 26, "rate": 2.0}),
            ("G",  1.1, {"type": "meend", "from": "r"}),
            ("M",  1.3, {"type": "meend", "from": "G"}),
            ("D",  1.9, {"type": "andolan", "cents": 24, "rate": 2.1}),
            ("N",  1.0, None),
            ("r'", 1.4, {"type": "meend", "from": "N"}),
            ("D",  1.3, {"type": "meend", "from": "N"}),
            ("M",  1.2, {"type": "meend", "from": "D"}),
            ("G",  1.0, None),
            ("r",  1.7, {"type": "meend", "from": "G"}),
            ("S",  2.2, {"type": "meend", "from": "r"}),
        ],
    },
    "bhairavi": {
        "name": "Raga Bhairavi",
        "thaat": "Bhairavi",
        "prahar": "Morning / Traditional Concert Finale (Sada Suhagin)",
        "vadi": "m",
        "samvadi": "S",
        "rasa": "Deep devotion, tenderness, bittersweet farewell (all four komal swars: r, g, d, n)",
        "shruti_overrides": {},
        "arohana":   ["S", "r", "g", "m", "P", "d", "n", "S'"],
        "avarohana": ["S'", "n", "d", "P", "m", "g", "r", "S"],
        "pakad":     ["m", "g", "S", "r", "S", "d.", "n.", "S"],
        "chalan": [
            ("S",  1.1, None),
            ("r",  1.2, {"type": "andolan", "cents": 28, "rate": 2.2}),
            ("g",  1.4, {"type": "meend", "from": "r"}),
            ("m",  1.6, {"type": "meend", "from": "g"}),
            ("P",  1.3, None),
            ("d",  1.4, {"type": "andolan", "cents": 30, "rate": 2.1}),
            ("n",  1.1, {"type": "meend", "from": "d"}),
            ("S'", 1.5, None),
            ("P",  1.2, {"type": "meend", "from": "d"}),
            ("m",  1.3, {"type": "murki", "notes": ["P", "m", "g"]}),
            ("g",  1.3, {"type": "meend", "from": "m"}),
            ("r",  1.2, {"type": "meend", "from": "g"}),
            ("S",  2.2, {"type": "meend", "from": "r"}),
        ],
    },
}


# ==============================================================================
# EXPRESSIVE CONTINUOUS-PITCH SYNTHESIS (MEEND, ANDOLAN, KAN-SWAR, MURKI)
# ==============================================================================
def _lowpass(sig, cutoff, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, min(nyq - 50.0, cutoff) / nyq, btype="low")
    return filtfilt(b, a, sig)


def _synth_tanpura(total_samples, sa_hz, level=0.042, has_pa=True):
    """4-string tanpura (auto-switches 1st string from Pa to Ma for Pa-less ragas like Malkauns/Marwa!)."""
    first_str = sa_hz * 0.75 if has_pa else sa_hz * (2.0 / 3.0)  # Mandra Pa or Mandra Ma
    freqs = [first_str, sa_hz * 0.5, sa_hz * 0.5008, sa_hz * 0.25]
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


def _render_pitch_contour(freq_curve, instrument="bansuri", amp=0.65):
    """Synthesize a smooth continuous frequency contour in Bansuri, Sitar, or Sarangi timbre."""
    n = len(freq_curve)
    t = np.linspace(0, n / SR, n, endpoint=False)
    phase = 2.0 * np.pi * np.cumsum(freq_curve) / SR

    if instrument == "sitar":
        # Rich jawari (curved bridge) plucked overtone bloom
        sig = np.zeros(n)
        weights = [0.75, 0.90, 0.72, 0.55, 0.42, 0.30, 0.22, 0.14, 0.08]
        for h, w in enumerate(weights, start=1):
            jawari = 1.0 + 0.22 * np.sin(2 * np.pi * (1.8 + 0.4 * h) * t)
            sig += w * jawari * np.sin(h * phase) * np.exp(-t * (0.85 + 0.28 * h))
        attack = 1 - np.exp(-t * 280)
        release = np.ones(n)
        rel_n = min(int(0.05 * SR), n // 4)
        if rel_n > 1:
            release[-rel_n:] = np.linspace(1.0, 0.0, rel_n)
        return _lowpass(sig * attack * release, 4200) * amp * 0.48

    elif instrument == "sarangi":
        # Bowed, vocal, warm odd+even formant sheen
        sig = (
            0.85 * np.sin(phase)
            + 0.58 * np.sin(2 * phase + 0.3)
            + 0.38 * np.sin(3 * phase)
            + 0.22 * np.sin(4 * phase)
            + 0.14 * np.sin(5 * phase)
            + 0.08 * np.sin(6 * phase)
        )
        env = (1 - np.exp(-t * 14)) * np.exp(-t * 0.22)
        rel_n = min(int(0.06 * SR), n // 3)
        if rel_n > 1:
            env[-rel_n:] *= np.linspace(1.0, 0.0, rel_n)
        return _lowpass(sig * env, 3000) * amp * 0.45

    else:  # "bansuri" (default: warm bamboo flute with subtle breathiness)
        sig = (
            1.00 * np.sin(phase)
            + 0.32 * np.sin(2 * phase)
            + 0.12 * np.sin(3 * phase)
            + 0.04 * np.sin(4 * phase)
        )
        breath = _lowpass(np.random.randn(n), 2200) * 0.025
        env = (1 - np.exp(-t * 18)) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.7 * t))
        rel_n = min(int(0.06 * SR), n // 3)
        if rel_n > 1:
            env[-rel_n:] *= np.linspace(1.0, 0.0, rel_n)
        return (sig + breath) * env * amp * 0.55


def _build_ornamented_contour(swar, dur_sec, sa_hz, ornament=None, overrides=None, just_intonation=True):
    """Build instantaneous frequency array f(t) for a single swar with Hindustani ornament."""
    n = max(100, int(SR * dur_sec))
    t = np.linspace(0, dur_sec, n, endpoint=False)
    target_hz = swar_to_hz(swar, sa_hz, just_intonation, overrides)

    if not ornament:
        # Subtle organic vocal vibrato (6 cents)
        return target_hz * (2.0 ** ((6.0 * np.sin(2 * np.pi * 4.5 * t) * (1 - np.exp(-t * 4))) / 1200.0))

    otype = ornament.get("type", "").lower()

    if otype == "meend":
        start_hz = swar_to_hz(ornament["from"], sa_hz, just_intonation, overrides)
        glide_frac = ornament.get("glide_frac", 0.42)
        glide_n = max(10, int(n * glide_frac))
        # Smooth S-curve (cosine interpolation in log-frequency space)
        s_curve = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0, 1, glide_n)))
        log_start, log_end = np.log2(start_hz), np.log2(target_hz)
        contour = np.empty(n)
        contour[:glide_n] = 2.0 ** (log_start + (log_end - log_start) * s_curve)
        contour[glide_n:] = target_hz
        return contour

    elif otype == "andolan":
        # Slow, soulful oscillation dipping/rising around the swar
        cents = ornament.get("cents", 35.0)
        rate = ornament.get("rate", 2.0)
        envelope = np.sin(np.pi * np.linspace(0, 1, n)) ** 0.6
        mod_cents = cents * envelope * np.sin(2 * np.pi * rate * t)
        return target_hz * (2.0 ** (mod_cents / 1200.0))

    elif otype == "kan":
        # Brief 65 ms grace-note flick before settling onto target swar
        grace_hz = swar_to_hz(ornament["grace"], sa_hz, just_intonation, overrides)
        g_n = min(int(SR * 0.065), n // 4)
        contour = np.full(n, target_hz)
        ramp = np.linspace(0, 1, g_n)
        contour[:g_n] = grace_hz * (1 - ramp ** 2) + target_hz * (ramp ** 2)
        return contour

    elif otype == "murki":
        # Rapid 3-note classical turn before settling on target
        turn_notes = [swar_to_hz(x, sa_hz, just_intonation, overrides) for x in ornament.get("notes", [swar])]
        turn_n = min(int(SR * 0.24), n // 2)
        seg_n = max(10, turn_n // len(turn_notes))
        contour = np.full(n, target_hz)
        pos = 0
        for f_n in turn_notes:
            end = min(turn_n, pos + seg_n)
            contour[pos:end] = f_n
            pos = end
        # Smooth transitions lightly (~8 ms moving average)
        win = max(3, int(SR * 0.008))
        kernel = np.ones(win) / win
        return np.convolve(contour, kernel, mode="same")

    return np.full(n, target_hz)


def _concat_with_crossfade(segments, xfade_ms=22):
    """Join audio note segments smoothly so slides and phrases breathe organically."""
    if not segments:
        return np.zeros(int(SR * 0.5))
    xf = int(SR * xfade_ms / 1000.0)
    out = segments[0].copy()
    for seg in segments[1:]:
        ov = min(xf, len(out) // 3, len(seg) // 3)
        if ov > 1:
            fade_out = np.linspace(1.0, 0.0, ov)
            fade_in = np.linspace(0.0, 1.0, ov)
            out[-ov:] = out[-ov:] * fade_out + seg[:ov] * fade_in
            out = np.concatenate([out, seg[ov:]])
        else:
            out = np.concatenate([out, seg])
    return out


def render_raga_showcase(raga_key, sa="C#4", bpm=92, instrument="bansuri",
                         just_intonation=True, include_chalan=True,
                         add_drone=True, out_file=None, export_mp3=False):
    """
    Render a full musical showcase of a Hindustani Raga in your chosen root (`sa`):
      1. Arohana (ascending scale with subtle legato meends)
      2. Avarohana (descending scale)
      3. Expressive Chalan / Alap phrase featuring authentic Meends, Andolans, Kan-swars & Murkis!
    """
    key = raga_key.lower()
    if key not in HINDUSTANI_RAGAS:
        raise ValueError(f"Unknown Hindustani raga '{raga_key}'. Available: {list(HINDUSTANI_RAGAS.keys())}")
    r = HINDUSTANI_RAGAS[key]
    sa_hz = parse_root_hz(sa)
    beat_sec = 60.0 / bpm
    ov = r.get("shruti_overrides", {})

    segments = []
    # 1. Arohana (ascending)
    prev = None
    for idx, sw in enumerate(r["arohana"]):
        dur = beat_sec * (1.25 if idx == len(r["arohana"]) - 1 else 0.72)
        orn = {"type": "meend", "from": prev, "glide_frac": 0.25} if prev else None
        fc = _build_ornamented_contour(sw, dur, sa_hz, orn, ov, just_intonation)
        segments.append(_render_pitch_contour(fc, instrument=instrument))
        prev = sw

    # Brief pause at Taar Sa
    segments.append(np.zeros(int(SR * 0.22)))

    # 2. Avarohana (descending)
    prev = None
    for idx, sw in enumerate(r["avarohana"]):
        dur = beat_sec * (1.35 if idx == len(r["avarohana"]) - 1 else 0.72)
        orn = {"type": "meend", "from": prev, "glide_frac": 0.28} if prev else None
        fc = _build_ornamented_contour(sw, dur, sa_hz, orn, ov, just_intonation)
        segments.append(_render_pitch_contour(fc, instrument=instrument))
        prev = sw

    # 3. Expressive Chalan / Alap with Meend, Andolan, Kan-swar, Murki
    if include_chalan and r.get("chalan"):
        segments.append(np.zeros(int(SR * 0.45)))
        for sw, beats, orn in r["chalan"]:
            fc = _build_ornamented_contour(sw, beat_sec * beats, sa_hz, orn, ov, just_intonation)
            segments.append(_render_pitch_contour(fc, instrument=instrument))

    melody = _concat_with_crossfade(segments, xfade_ms=26)
    pad_tail = int(SR * 1.1)
    total = len(melody) + pad_tail
    mix = np.zeros(total)
    mix[:len(melody)] = melody

    if add_drone:
        has_pa = ("P" in r["arohana"] or "P" in r["avarohana"])
        mix += _synth_tanpura(total, sa_hz, has_pa=has_pa)

    fade = min(int(SR * 0.8), total)
    mix[-fade:] *= np.linspace(1.0, 0.0, fade)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = np.tanh((mix / peak) * 1.12) * 0.90

    safe_sa = str(sa).replace("#", "sharp").replace(" ", "")
    out = out_file or f"hindustani_{key}_{safe_sa}_{instrument}.wav"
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
    """Print a summary table of all 10 Hindustani Ragas."""
    print(f"{'Key':<16} {'Name':<24} {'Thaat':<11} {'Vadi/Sam':<9} {'Prahar'}")
    print("-" * 92)
    for k, v in HINDUSTANI_RAGAS.items():
        vs = f"{v['vadi']}/{v['samvadi']}"
        print(f"{k:<16} {v['name']:<24} {v['thaat']:<11} {vs:<9} {v['prahar']}")


def describe_raga(raga_key, sa="C#4"):
    """Print Arohana, Avarohana, Pakad, and exact Hz frequencies for your chosen root Sa."""
    key = raga_key.lower()
    r = HINDUSTANI_RAGAS[key]
    sa_hz = parse_root_hz(sa)
    ov = r.get("shruti_overrides", {})
    print(f"=== {r['name']} | Root Sa = {sa} ({sa_hz:.2f} Hz) ===")
    print(f"Thaat:     {r['thaat']}  |  Vadi: {r['vadi']}  |  Samvadi: {r['samvadi']}")
    print(f"Prahar:    {r['prahar']}")
    print(f"Mood:      {r['rasa']}")
    print(f"Arohana:   {' '.join(r['arohana'])}")
    print(f"Avarohana: {' '.join(r['avarohana'])}")
    print(f"Pakad:     {' '.join(r['pakad'])}")
    freqs = [f"{sw}:{swar_to_hz(sw, sa_hz, True, ov):.1f}Hz" for sw in r["arohana"]]
    print("Swar Hz:   " + ", ".join(freqs))


if __name__ == "__main__":
    list_ragas()
    print()
    describe_raga("bhairav", sa="C#4")
