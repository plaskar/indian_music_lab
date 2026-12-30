"""
carnatic_talas.py — 10 Classical Carnatic Talas with Konnakol/Solkattu & Mridangam Synth
========================================================================================
Includes:
  - 10 iconic Carnatic Talas (Adi, Rupaka, Misra Chapu, Khanda Chapu, Tisra Eka,
    Khanda Ata, Sankirna Chapu, Misra Jhampa, Tisra Triputa, Chatusra Dhruva)
  - Authentic Anga notation (Laghu I, Drutam O, Anudrutam U, Chapu groupings)
  - Konnakol (spoken solkattu syllables: Ta Ka Di Mi, Ta Ki Ta, Ta Ka Jo Nu, Thom, Nam, Dhim)
  - Nadai / Gati support (Tisra=3, Chatusra=4, Khanda=5, Misra=7 subdivisions per beat)
  - Korvai generator (Carnatic mathematical triple-cadence landing on Samam/Edam!)
  - Synthesized Mridangam (Valanthalai treble head + Thoppi gumki bass pitch-glide) + Tambura

Quick Start:
    import carnatic_talas as ct
    ct.list_talas()
    ct.describe_tala("misra_chapu")
    ct.render_tala("adi", bpm=96, cycles=2, out_file="adi_tala.wav")
"""

import os
import shutil
import subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt

SR = 44100
DEFAULT_SHRUTI = 293.66  # D4 (2 Kattai — classic Carnatic concert mridangam pitch)

# ------------------------------------------------------------------------------
# STANDARD KONNAKOL PHRASE BUILDING BLOCKS (Jati / Gati Vocabulary)
# ------------------------------------------------------------------------------
KONNAKOL_JATIS = {
    3: ["Ta", "Ki", "Ta"],                                        # Tisra
    4: ["Ta", "Ka", "Di", "Mi"],                                  # Chatusra
    5: ["Ta", "Ka", "Ta", "Ki", "Ta"],                            # Khanda
    7: ["Ta", "Ki", "Ta", "Ta", "Ka", "Di", "Mi"],                # Misra
    9: ["Ta", "Ka", "Di", "Mi", "Ta", "Ka", "Ta", "Ki", "Ta"],    # Sankirna
}

# ------------------------------------------------------------------------------
# 10 CLASSICAL CARNATIC TALAS
# ------------------------------------------------------------------------------
CARNATIC_TALAS = {
    "adi": {
        "name": "Adi Tala (Chatusra Jati Triputa)",
        "aksharas": 8,
        "angas": "I4 O O",
        "grouping": [4, 2, 2],
        "subdiv": 4,  # Chatusra nadai (4 matras per akshara = 32 pulses)
        "default_bpm": 88,
        "konnakol": [
            # Laghu (4 beats = 16 pulses)
            "Tha", "Di", "Ki", "Ta",   "Thom", "Ki", "Ta", "Ta",
            "Nam", "Ki", "Ta", "Ta",   "Dhim", "Ki", "Ta", "Ta",
            # Drutam 1 (2 beats = 8 pulses)
            "Tha", "Ka", "Di", "Mi",   "Tha",  "Ka", "Jo", "Nu",
            # Drutam 2 (2 beats = 8 pulses)
            "Thom", "-", "Ta", "Ka",   "Dhim", "Ki", "Ta", "Thom",
        ],
        "notes": "The backbone of Carnatic concerts (8 beats: Clap-3 fingers | Clap-Wave | Clap-Wave). Classic Sarvalaghu groove.",
    },
    "rupaka": {
        "name": "Rupaka Tala (Chatusra Jati)",
        "aksharas": 6,
        "angas": "O I4",
        "grouping": [2, 4],
        "subdiv": 2,
        "default_bpm": 112,
        "konnakol": [
            # Drutam (2 beats = 4 pulses)
            "Thom", "Ki",  "Ta",  "Ka",
            # Laghu (4 beats = 8 pulses)
            "Dhim", "Ki",  "Nam", "Ki",
            "Tha",  "Ka",  "Di",  "Mi",
        ],
        "notes": "6 beats (Drutam 2 + Laghu 4). In fast concerts often felt in 3 (Tisra-like 1-2-3 pulse); huge favorite for kritis.",
    },
    "misra_chapu": {
        "name": "Misra Chapu",
        "aksharas": 7,
        "angas": "3 + 2 + 2 (Chapu)",
        "grouping": [3, 2, 2],
        "subdiv": 2,
        "default_bpm": 144,
        "konnakol": [
            # 3 beats (6 pulses)
            "Tha",  "-",  "Ki",  "-",  "Ta",  "-",
            # 2 beats (4 pulses)
            "Thom", "-",  "Ka",  "Ta",
            # 2 beats (4 pulses)
            "Dhim", "Ki", "Nam", "Ta",
        ],
        "notes": "Electrifying 7-beat cycle (3+2+2) with a syncopated silent/open start — one of John McLaughlin & Zakir Hussain's favorite Shakti meters!",
    },
    "khanda_chapu": {
        "name": "Khanda Chapu",
        "aksharas": 5,
        "angas": "2 + 3 (Chapu)",
        "grouping": [2, 3],
        "subdiv": 2,
        "default_bpm": 148,
        "konnakol": [
            # 2 beats (4 pulses)
            "Thom", "-",  "Ta",  "Ka",
            # 3 beats (6 pulses)
            "Dhim", "Ki", "Nam", "Ta", "Ki", "Ta",
        ],
        "notes": "Punchy, driving 5-beat cycle (2+3). Instantly recognizable in fast Carnatic krithis and jazz-fusion odd-meter grooves.",
    },
    "tisra_eka": {
        "name": "Tisra Eka Tala",
        "aksharas": 3,
        "angas": "I3",
        "grouping": [3],
        "subdiv": 4,
        "default_bpm": 96,
        "konnakol": [
            "Tha",  "Ka", "Di", "Mi",
            "Thom", "Ki", "Ta", "Ta",
            "Dhim", "Ki", "Nam","Ta",
        ],
        "notes": "Compact 3-beat Laghu cycle (12 pulses in Chatusra nadai), often used for brisk tillanas and western-style 3/4 Carnatic pieces.",
    },
    "khanda_ata": {
        "name": "Khanda Jati Ata Tala",
        "aksharas": 14,
        "angas": "I5 I5 O O",
        "grouping": [5, 5, 2, 2],
        "subdiv": 2,
        "default_bpm": 124,
        "konnakol": [
            # I5 (10 pulses)
            "Tha",  "-",  "Ka", "Ta", "Ki", "Ta", "Thom", "-", "Nam", "Ta",
            # I5 (10 pulses)
            "Dhim", "-",  "Ki", "Ta", "Ta", "Ka", "Dhim", "-", "Nam", "Ta",
            # O (4 pulses)
            "Tha",  "Ka", "Di", "Mi",
            # O (4 pulses)
            "Thom", "Ki", "Nam","Ta",
        ],
        "notes": "Grand 14-beat varnams favorite (5+5+2+2). Two broad 5-beat Laghus resolve into two crisp 2-beat Drutams.",
    },
    "sankirna_chapu": {
        "name": "Sankirna Chapu",
        "aksharas": 9,
        "angas": "2 + 2 + 2 + 3 (Chapu)",
        "grouping": [2, 2, 2, 3],
        "subdiv": 2,
        "default_bpm": 138,
        "konnakol": [
            "Thom", "-",  "Ta",  "Ka",        # 2
            "Dhim", "-",  "Ki",  "Ta",        # 2
            "Nam",  "-",  "Ta",  "Ka",        # 2
            "Tha",  "Ki", "Thom","Ki", "Nam", "Ta",  # 3
        ],
        "notes": "Intricate 9-beat Chapu cycle (4+5 or 2+2+2+3), famed for virtuosic percussion solos (Tani Avartanam) and pallavis.",
    },
    "misra_jhampa": {
        "name": "Misra Jati Jhampa Tala",
        "aksharas": 10,
        "angas": "I7 U O",
        "grouping": [7, 1, 2],
        "subdiv": 2,
        "default_bpm": 120,
        "konnakol": [
            # I7 (14 pulses)
            "Tha", "Ki", "Ta", "Ta", "Ka", "Di", "Mi",
            "Thom","-",  "Nam","Ta", "Dhim","Ki","Ta",
            # U (1 beat = 2 pulses)
            "Cha", "Pu",
            # O (2 beats = 4 pulses)
            "Thom","Ki", "Nam","Ta",
        ],
        "notes": "Asymmetric 10-beat Suladi Sapta Tala (7+1+2) featuring the rare single-beat Anudrutam ('U') before the closing Drutam.",
    },
    "tisra_triputa": {
        "name": "Tisra Jati Triputa",
        "aksharas": 7,
        "angas": "I3 O O",
        "grouping": [3, 2, 2],
        "subdiv": 2,
        "default_bpm": 122,
        "konnakol": [
            # I3 (6 pulses)
            "Tha",  "Ka", "Di", "Mi", "Nam", "Ta",
            # O (4 pulses)
            "Thom", "Ki", "Ta", "Ka",
            # O (4 pulses)
            "Dhim", "Ki", "Nam","Ta",
        ],
        "notes": "The formal Suladi Sapta sibling of Misra Chapu (3+2+2), but anchored firmly with a clear Laghu clap on Beat 1.",
    },
    "chatusra_dhruva": {
        "name": "Chatusra Jati Dhruva Tala",
        "aksharas": 14,
        "angas": "I4 O I4 I4",
        "grouping": [4, 2, 4, 4],
        "subdiv": 2,
        "default_bpm": 116,
        "konnakol": [
            # I4 (8 pulses)
            "Tha",  "-",  "Di", "Mi", "Thom", "-", "Nam", "Ta",
            # O (4 pulses)
            "Cha",  "Pu", "Ta", "Ka",
            # I4 (8 pulses)
            "Dhim", "-",  "Ki", "Ta", "Tha",  "Ka", "Di", "Mi",
            # I4 (8 pulses)
            "Thom", "Ki", "Nam","Ta", "Dhim", "Ki", "Ta", "Ka",
        ],
        "notes": "Stately 14-beat royal tala (4+2+4+4) used in Suladi compositions and elaborate Ragam-Tanam-Pallavi showcases.",
    },
}


# ==============================================================================
# MRIDANGAM + TAMBURA SYNTHESIS ENGINE
# ==============================================================================
def _bandpass(sig, low, high, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, [max(20.0, low) / nyq, min(nyq - 50.0, high) / nyq], btype="band")
    return filtfilt(b, a, sig)


def _lowpass(sig, cutoff, sr=SR, order=2):
    nyq = sr / 2.0
    b, a = butter(order, min(nyq - 50.0, cutoff) / nyq, btype="low")
    return filtfilt(b, a, sig)


def _synth_mridangam_nam(dur=0.30, pitch=DEFAULT_SHRUTI, accent=1.0):
    """Valanthalai (right head) crisp rim stroke 'Nam' / 'Chapu' (bright harmonic ring)."""
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.55 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 9.5)
        + 0.72 * np.sin(2 * np.pi * (2.0 * pitch) * t) * np.exp(-t * 12.5)
        + 0.42 * np.sin(2 * np.pi * (3.01 * pitch) * t) * np.exp(-t * 17.5)
        + 0.20 * np.sin(2 * np.pi * (4.02 * pitch) * t) * np.exp(-t * 26.0)
    )
    attack = _bandpass(np.random.randn(len(t)), 1400, 7000) * np.exp(-t * 180) * 0.55
    return (sig + attack) * (1 - np.exp(-t * 1100)) * accent * 0.72


def _synth_mridangam_dhim(dur=0.38, pitch=DEFAULT_SHRUTI, accent=1.0):
    """Open singing 'Dhim' on the Valanthalai center-ring (warm fundamental)."""
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.85 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 6.8)
        + 0.45 * np.sin(2 * np.pi * (2.0 * pitch) * t) * np.exp(-t * 10.5)
        + 0.16 * np.sin(2 * np.pi * (2.99 * pitch) * t) * np.exp(-t * 16.0)
    )
    attack = _bandpass(np.random.randn(len(t)), 700, 3600) * np.exp(-t * 150) * 0.28
    return (sig + attack) * (1 - np.exp(-t * 850)) * accent * 0.76


def _synth_mridangam_chapu(dur=0.36, pitch=DEFAULT_SHRUTI, accent=1.0):
    """Meetu / Araichapu — ringing octave-overtone slap iconic to Carnatic percussion."""
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.22 * np.sin(2 * np.pi * pitch * t) * np.exp(-t * 10)
        + 0.88 * np.sin(2 * np.pi * (2.0 * pitch) * t) * np.exp(-t * 8.0)
        + 0.38 * np.sin(2 * np.pi * (3.0 * pitch) * t) * np.exp(-t * 13.0)
    )
    attack = _bandpass(np.random.randn(len(t)), 1800, 7500) * np.exp(-t * 190) * 0.45
    return (sig + attack) * (1 - np.exp(-t * 1200)) * accent * 0.72


def _synth_mridangam_closed(dur=0.08, freq=460.0, accent=1.0):
    """Crisp closed strokes: Ta, Ka, Ki, Di, Mi, Jo, Nu."""
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f_curve = freq * (1 + 0.30 * np.exp(-t * 110))
    phase = 2 * np.pi * np.cumsum(f_curve) / SR
    body = np.sin(phase) * np.exp(-t * 64) * 0.58
    snap = _bandpass(np.random.randn(len(t)), 900, 5200) * np.exp(-t * 130) * 0.72
    return (body + snap) * (1 - np.exp(-t * 1400)) * accent * 0.70


def _synth_thoppi_thom(dur=0.38, f_start=92.0, f_end=72.0, accent=1.0):
    """Left-hand Thoppi bass 'Thom' (classic downward/dough-weighted mridangam boom)."""
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = f_end + (f_start - f_end) * np.exp(-t * 9.0)
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sig = (
        0.95 * np.sin(phase) * np.exp(-t * 7.2)
        + 0.30 * np.sin(2 * phase) * np.exp(-t * 13.0)
    )
    thump = _lowpass(np.random.randn(len(t)), 280) * np.exp(-t * 90) * 0.45
    return (sig + thump) * (1 - np.exp(-t * 600)) * accent * 0.88


def render_solkattu(syllable, accent=1.0, shruti=DEFAULT_SHRUTI):
    """Map a Carnatic konnakol / mridangam syllable to its synthesized sound."""
    s = syllable.strip().lower()
    if s in ("-", "", "rest"):
        return np.zeros(int(SR * 0.04))
    if s in ("thom", "dhom", "gum"):
        return _synth_thoppi_thom(0.38, 96.0, 72.0, accent)
    if s in ("tha", "dha"):
        return 0.65 * _synth_thoppi_thom(0.36, 94.0, 74.0, accent) + 0.62 * _synth_mridangam_nam(0.36, shruti, accent)
    if s in ("dhim", "din", "dhin"):
        return 0.62 * _synth_thoppi_thom(0.38, 90.0, 70.0, accent) + 0.66 * _synth_mridangam_dhim(0.38, shruti, accent)
    if s in ("nam", "na", "lan"):
        return _synth_mridangam_nam(0.30, shruti, accent)
    if s in ("cha", "pu", "chapu", "meetu"):
        return _synth_mridangam_chapu(0.36, shruti, accent)
    if s in ("ta", "di"):
        return _synth_mridangam_closed(0.08, 520.0, accent * 0.92)
    if s in ("ki", "mi"):
        return _synth_mridangam_closed(0.075, 410.0, accent * 0.85)
    if s in ("ka", "jo", "nu", "gu"):
        return _synth_mridangam_closed(0.08, 280.0, accent * 0.84)
    return _synth_mridangam_closed(0.08, 440.0, accent * 0.80)


def synth_tambura(total_samples, sa=DEFAULT_SHRUTI / 2.0, level=0.040):
    """Warm Carnatic tambura drone (Pa - Sa - Sa - Mandra Sa)."""
    freqs = [sa * 1.5, sa, sa * 1.0012, sa * 0.5]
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
        env = (1 - np.exp(-lt * 16)) * np.exp(-lt * 0.90)
        seg = s * env * level
        drone[start:start + len(seg)] += seg
    return _lowpass(drone, 2500)


def build_korvai(purvangam, uttarangam_phrase, gap=2):
    """
    Construct a Carnatic Korvai: Purvangam (opening build) + Uttarangam (3x cadence with karvai gap).
    Example (32 pulses = 1 cycle of Adi Tala in Chatusra nadai):
        purvangam (11) + 3*(5) + 2*(3) = 11 + 15 + 6 = 32 pulses -> lands right on Samam!
    """
    karvai = ["-"] * gap
    uttarangam = uttarangam_phrase + karvai + uttarangam_phrase + karvai + uttarangam_phrase
    return list(purvangam) + uttarangam


def build_carnatic_accents(tala_key, samam=1.34, anga_head=1.15, weak=0.72):
    """Generate per-slot accents matching each Anga (Laghu/Drutam/Chapu) start."""
    t = CARNATIC_TALAS[tala_key.lower()]
    sub = t["subdiv"]
    accents = []
    for idx, size in enumerate(t["grouping"]):
        head = samam if idx == 0 else anga_head
        slots = size * sub
        accents.extend([head] + [weak] * (slots - 1))
    return accents


def render_konnakol_sequence(syllables, bpm=100, subdiv=4, accents=None,
                             shruti=DEFAULT_SHRUTI, add_drone=True,
                             out_file="carnatic_tala.wav", export_mp3=False, seed=7):
    """Render any list of Carnatic konnakol/mridangam syllables to WAV (and optional MP3)."""
    np.random.seed(seed)
    step_samples = int(SR * (60.0 / (bpm * subdiv)))
    total_samples = len(syllables) * step_samples + int(SR * 1.2)
    mix = np.zeros(total_samples)

    for i, syl in enumerate(syllables):
        if syl.strip() in ("-", "", "rest"):
            continue
        acc = accents[i] if (accents is not None and i < len(accents)) else 1.0
        jitter = int(np.random.uniform(-0.002, 0.002) * SR)
        vel = acc * np.random.uniform(0.95, 1.04)
        start = max(0, i * step_samples + jitter)
        hit = render_solkattu(syl, accent=vel, shruti=shruti)
        end = min(total_samples, start + len(hit))
        mix[start:end] += hit[:end - start]

    if add_drone:
        mix += synth_tambura(total_samples, sa=shruti / 2.0)

    fade = min(int(SR * 0.5), total_samples)
    mix[-fade:] *= np.linspace(1.0, 0.0, fade)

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


def render_tala(tala_key, bpm=None, cycles=2, nadai=None, shruti=DEFAULT_SHRUTI,
                add_drone=True, out_file=None, export_mp3=False):
    """
    Render one of the 10 Carnatic talas.
    Optional `nadai`: override subdivision with a Jati integer (3=Tisra, 4=Chatusra, 5=Khanda, 7=Misra)
    to hear the exact same tala cycle spoken in a new Nadai/Gati!
    """
    key = tala_key.lower()
    if key not in CARNATIC_TALAS:
        raise ValueError(f"Unknown Carnatic tala '{tala_key}'. Available: {list(CARNATIC_TALAS.keys())}")
    t = CARNATIC_TALAS[key]
    use_bpm = bpm if bpm is not None else t["default_bpm"]

    if nadai is None:
        cycle_syls = t["konnakol"]
        sub = t["subdiv"]
        acc_cycle = build_carnatic_accents(key)
    else:
        if nadai not in KONNAKOL_JATIS:
            raise ValueError(f"nadai must be one of {list(KONNAKOL_JATIS.keys())}")
        sub = nadai
        pattern = KONNAKOL_JATIS[nadai]
        cycle_syls = []
        acc_cycle = []
        for g_idx, g_size in enumerate(t["grouping"]):
            for beat in range(g_size):
                beat_syls = list(pattern)
                if beat == 0:
                    beat_syls[0] = "Tha" if g_idx == 0 else "Thom"
                cycle_syls.extend(beat_syls)
                head = 1.34 if (g_idx == 0 and beat == 0) else (1.14 if beat == 0 else 0.94)
                acc_cycle.extend([head] + [0.70] * (nadai - 1))

    seq = cycle_syls * cycles + ["Tha"]
    acc = acc_cycle * cycles + [1.38]
    out = out_file or f"carnatic_{key}{'_nadai' + str(nadai) if nadai else ''}.wav"
    return render_konnakol_sequence(
        seq, bpm=use_bpm, subdiv=sub, accents=acc,
        shruti=shruti, add_drone=add_drone,
        out_file=out, export_mp3=export_mp3,
    )


def list_talas():
    """Print a table of all 10 Carnatic Talas."""
    print(f"{'Key':<18} {'Name':<32} {'Beats':>5}  {'Angas'}")
    print("-" * 80)
    for k, v in CARNATIC_TALAS.items():
        print(f"{k:<18} {v['name']:<32} {v['aksharas']:>5}  {v['angas']}")


def describe_tala(tala_key):
    """Print the Anga structure and Konnakol solkattu for a Carnatic tala."""
    key = tala_key.lower()
    t = CARNATIC_TALAS[key]
    print(f"=== {t['name']} ({t['aksharas']} aksharas | {t['angas']}) ===")
    idx = 0
    chunks = []
    for size in t["grouping"]:
        seg = t["konnakol"][idx:idx + size * t["subdiv"]]
        chunks.append(" ".join(seg))
        idx += size * t["subdiv"]
    print("Konnakol: " + "  |  ".join(chunks))
    print(f"Notes:    {t['notes']}")


if __name__ == "__main__":
    list_talas()
    print()
    describe_tala("misra_chapu")
