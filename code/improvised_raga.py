"""
improvised_raga.py — Improvised Raga Pieces for Guitar (.wav + MuseScore .musicxml & .mid)
==========================================================================================
Writes a short guitar piece in a Hindustani raga (default: Yaman), set to a tala:
  1. Arohana and avarohana: the plain scale, up then down
  2. Theme: the raga's pakad (signature phrase)
  3. Development: phrases that grow higher and denser, then come back down. They are built from
     one short motif, sequences (paltas) and a refrain (mukhda) that leads back to sam
  4. Tihai: one phrase played three times, so that its last note, Sa, lands on sam (beat 1)

How the improvisation follows the raga:
  - Rising lines use the arohana and falling lines the avarohana (see `_step`)
  - Every phrase is built backwards from its resting note: vadi, samvadi, Sa or Pa
Accents carry the rhythm: sam, vibhag starts and groupings such as 3+3+2 or 3+3+3+3+4 are
plucked harder and brighter, marked ">" in the score, and have a higher MIDI velocity.

Quick Start:
    import improvised_raga as ir
    info = ir.improvise_raga(cycles=6, bpm=90, seed=42)      # writes .wav, .musicxml, .mid
    notes = ir.generate_improvisation(cycles=4, seed=7)      # only the notes, no files
    print(ir.notes_to_text(notes))

CLI Usage (Ubuntu / Terminal):
    python3 code/improvised_raga.py
    python3 code/improvised_raga.py --cycles 8 --bpm 110 --density 0.8 --seed random
"""

import argparse
import math
import os
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, lfilter

import audio_to_musescore as a2m
import hindustani_ragas as hr
import hindustani_talas as ht
import shakti_chords as sc

SR = 44100

# D3 is the open 4th string of a guitar, and mandra Pa (A2) is the open 5th string. The notes
# used here (mandra Pa up to taar Ga, F#4) then all lie within the first few frets.
DEFAULT_SA = "D3"
GUITAR_LOW, GUITAR_HIGH = 40, 83   # MIDI range: open low E string to 19th fret of the high E

STEPS = a2m.DIVISIONS              # grid steps per matra: 1 matra = quarter note, 1 step = 16th

# Melody pitches below are semitones from Sa: 0 = S, 4 = G, 12 = S', -1 = N.
LOWEST, HIGHEST = -5, 16           # mandra Pa ... taar Ga

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUSIC_DIR = os.path.join(PROJECT_ROOT, "output", "music")
SCORE_DIR = os.path.join(PROJECT_ROOT, "output", "musescore")


# ==============================================================================
# 1. RAGA GRAMMAR (WHICH NOTE MAY FOLLOW WHICH)
# ==============================================================================
def _semitone(swar):
    """Swar token to semitones above Sa: "G" -> 4, "N." -> -1, "S'" -> 12."""
    octave = {"'": 12, ".": -12}.get(swar[-1], 0)
    return hr.ET_SEMITONES[swar.rstrip("'.")] + octave


def _raga_scale(raga):
    """Collect what the improviser needs from a HINDUSTANI_RAGAS entry, in semitones from Sa."""
    def ladder(swars):
        # Extend the written octave downwards and upwards, without filling in skipped notes
        base = {_semitone(s) for s in swars}
        below = {p - 12 for p in base if p - 12 < min(base)}
        above = {p + 12 for p in base if p + 12 > max(base)}
        return sorted(base | below | above)

    names = {_semitone(s) % 12: s.rstrip("'.") for s in raga["arohana"] + raga["avarohana"]}
    # Resting notes and how strongly phrases are drawn to them
    rest_notes = {hr.ET_SEMITONES["S"]: 1.0, hr.ET_SEMITONES[raga["samvadi"]]: 1.5,
                  hr.ET_SEMITONES[raga["vadi"]]: 2.0}
    if "P" in names.values():
        rest_notes.setdefault(hr.ET_SEMITONES["P"], 1.0)
    return {
        "up": ladder(raga["arohana"]),
        "down": ladder(raga["avarohana"]),
        "names": names,
        "rest_notes": rest_notes,
        "vadi": hr.ET_SEMITONES[raga["vadi"]],
        "pakad": [_semitone(s) for s in raga["pakad"]],
    }


def _swar_name(pitch, scale):
    """Semitones above Sa back to a swar token."""
    return scale["names"][pitch % 12] + {-1: ".", 0: "", 1: "'"}[pitch // 12]


def _step(pitch, move, ladder):
    """Move up (+) or down (-) by a number of ladder steps; None if the ladder ends."""
    if move > 0:
        reachable = [p for p in ladder if p > pitch]
    else:
        reachable = [p for p in reversed(ladder) if p < pitch]
    return reachable[abs(move) - 1] if len(reachable) >= abs(move) else None


def _line_to(landing, shape, groups, scale):
    """
    Build a phrase backwards from its landing note, or return None if it leaves the scale.
    Upward moves walk the arohana and downward ones the avarohana. A palta stays on one of the
    two throughout: in N D P, D P M the step back up only restarts the falling figure.
    """
    palta_ladder = {"palta_up": scale["up"], "palta_down": scale["down"]}.get(shape)
    notes = [landing]
    for move in reversed(_shape_moves(shape, groups)):
        ladder = palta_ladder or (scale["up"] if move > 0 else scale["down"])
        before = _step(notes[0], -move, ladder)
        if before is None:
            return None
        notes.insert(0, before)
    return notes


# ==============================================================================
# 2. RHYTHM: A PHRASE IS A LIST OF GROUPS, EACH GROUP A LIST OF NOTE LENGTHS IN STEPS
#    e.g. [[2, 1], [1, 1, 1], [2]] = 3+3+2, with the accent on the first note of each group
# ==============================================================================
_CELLS = {
    2: [[2], [1, 1]],
    3: [[3], [2, 1], [1, 2], [1, 1, 1]],
    4: [[4], [2, 2], [3, 1], [2, 1, 1], [1, 1, 2], [1, 1, 1, 1]],
    6: [[6], [4, 2], [2, 2, 2], [4, 1, 1], [2, 1, 1, 2], [2, 2, 1, 1]],
    8: [[4, 4], [4, 2, 2], [2, 2, 4], [2, 2, 2, 2], [2, 2, 2, 1, 1], [2, 1, 1, 2, 1, 1],
        [1, 1, 2, 1, 1, 2], [1, 1, 1, 1, 2, 1, 1], [1] * 8],
}


def _group_sizes(length, rate, syncopation, rng):
    """Split a phrase into accent groups: syncopated (built on 3s) or straight (2 beats each)."""
    if length < 8:
        return [length - 2, 2] if length >= 4 else [length]
    if rng.random() > syncopation or (length == 8 and rate < 0.4):
        fours = length // 4                        # straight: 8s, with a last group of 4
        return [8] * ((fours - 1) // 2) + ([4] if fours % 2 == 0 else []) + [4]

    pulse = 1 if rate > 0.45 or length == 8 else 2  # count in 16ths when busy, else in 8ths
    n = length // pulse
    sizes = {0: [3] * (n // 3),
             1: [3] * (n // 3 - 1) + [4],           # 16 -> 3+3+3+3+4,  10 -> 3+3+4
             2: [3] * (n // 3) + [2]}[n % 3]        #  8 -> 3+3+2
    if rng.random() < 0.4:                          # e.g. 3+2+3, keeping a long last note
        head, tail = sizes[:-1], sizes[-1:]
        if n % 3 == 2:
            head, tail = sizes[1:], sizes[:1]
        sizes = [int(s) for s in rng.permutation(head)] + tail
    return [s * pulse for s in sizes]


def _make_rhythm(length, rate, syncopation, rng):
    """Random rhythm filling `length` steps. `rate` = notes per step; the last note is held."""
    sizes = _group_sizes(length, rate, syncopation, rng)
    groups = []
    for size in sizes[:-1]:
        cells = _CELLS[size]
        weights = np.array([math.exp(-12.0 * abs(len(c) / size - rate)) for c in cells])
        groups.append(cells[rng.choice(len(cells), p=weights / weights.sum())])
    return groups + [[sizes[-1]]]


def _rhythm_with_count(count, length, syncopation, rng):
    """Random rhythm with exactly `count` notes in `length` steps (for fixed note sequences)."""
    for _ in range(300):
        groups = _make_rhythm(length, count / length, syncopation, rng)
        if sum(map(len, groups)) == count:
            return groups
    even = length // count                          # fallback: even notes, long last one
    return [[even] * (count - 1)] * (count > 1) + [[length - even * (count - 1)]]


# ==============================================================================
# 3. MELODIC SHAPES
# ==============================================================================
_SHAPES = ["arch", "valley", "rise", "fall", "hover", "zigzag_up", "zigzag_down",
           "palta_up", "palta_down"]


def _shape_moves(shape, groups):
    """Steps between the notes, in playing order. Paltas repeat one figure per accent group, a step further on."""
    counts = [len(g) for g in groups]
    n = sum(counts) - 1
    if shape == "arch":
        rising = (n + 1) // 2
        return [1] * rising + [-1] * (n - rising)
    if shape == "valley":
        falling = (n + 1) // 2
        return [-1] * falling + [1] * (n - falling)
    if shape in ("palta_up", "palta_down"):         # e.g. N D P, D P M, P M G ...
        way = 1 if shape == "palta_up" else -1
        moves = []
        for c in counts[:-1]:
            if c == 1:
                moves += [way]
            elif c == 2:                            # broken thirds: N P, D M, P G ...
                moves += [2 * way, -way]
            else:
                moves += [way] * (c - 1) + [-way * min(c - 2, 2)]
        return moves
    pattern = {"rise": [1], "fall": [-1], "hover": [1, -1, -1, 1],
               "zigzag_up": [1, 1, -1], "zigzag_down": [-1, -1, 1]}[shape]
    return (pattern * n)[:n]


def _choose_phrase(groups, scale, low, high, rng, previous=None, following=None,
                   landings=None, energy=0.5, avoid=()):
    """
    Try every shape on every resting note and keep the best fit: inside the register, close to
    the previous (and following) note, drawn to vadi/samvadi, with some chance.
    Returns (notes, shape).
    """
    if landings is None:
        landings = [p for p in range(low, high + 1) if p % 12 in scale["rest_notes"]]
    best, best_score = None, -1e9
    for shape in _SHAPES:
        for landing in landings:
            notes = _line_to(landing, shape, groups, scale)
            if notes is None or min(notes) < low or max(notes) > high:
                continue
            score = scale["rest_notes"].get(landing % 12, 0.0) + rng.normal(0.0, 0.9)
            score -= 0.15 * abs(np.mean(notes) - (low + high) / 2.0)
            score -= 1.5 * ((shape in avoid) + (landing in avoid))
            if shape.startswith("palta"):
                score += 1.5 * energy
            if shape == "hover" and len(notes) > 6:
                score -= 2.0                        # long hovering lines go nowhere
            for near, edge in ((previous, notes[0]), (following, notes[-1])):
                if near is not None:
                    leap = abs(edge - near)
                    score -= 1.0 if leap == 0 else 0.1 * leap + 1.0 * max(0, leap - 5)
            if score > best_score:
                best, best_score = (notes, shape), score
    if best is None:                                # nothing fits: widen the register a little
        return _choose_phrase(groups, scale, max(LOWEST, low - 2), min(HIGHEST, high + 2), rng,
                              previous, following, landings, energy, avoid)
    return best


# ==============================================================================
# 4. COMPOSING THE PIECE
# ==============================================================================
def _check_inputs(raga, cycles, bpm, sa, tala, seed, density, adventure):
    """Validate the user's controls; returns (raga_key, tala_key, sa_hz, sa_midi)."""
    raga_key, tala_key = str(raga).lower(), str(tala).lower()
    if raga_key not in hr.HINDUSTANI_RAGAS:
        raise ValueError(f"Unknown raga '{raga}'. Available: {list(hr.HINDUSTANI_RAGAS)}")
    if tala_key not in ht.HINDUSTANI_TALAS:
        raise ValueError(f"Unknown tala '{tala}'. Available: {list(ht.HINDUSTANI_TALAS)}")
    if isinstance(cycles, bool) or not isinstance(cycles, (int, np.integer)) or not 1 <= cycles <= 100:
        raise ValueError(f"cycles must be a whole number from 1 to 100, got {cycles!r}")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or seed < 0):
        raise ValueError(f"seed must be a whole number, 0 or higher (or None), got {seed!r}")
    for name, value, low, high in (("bpm", bpm, 30, 240), ("density", density, 0, 1),
                                   ("adventure", adventure, 0, 1)):
        if isinstance(value, bool) or not isinstance(value, (int, float, np.number)) or not low <= value <= high:
            raise ValueError(f"{name} must be a number from {low} to {high}, got {value!r}")
    sa_hz = hr.parse_root_hz(sa)
    if not (math.isfinite(sa_hz) and sa_hz > 0):
        raise ValueError(f"sa must be a note name or a positive frequency in Hz, got {sa!r}")
    sa_midi = int(round(69 + 12 * math.log2(sa_hz / 440.0)))
    if sa_midi + LOWEST < GUITAR_LOW or sa_midi + HIGHEST > GUITAR_HIGH:
        raise ValueError(f"sa={sa!r} puts notes outside the guitar's range. Use A2 to G4 (default {DEFAULT_SA}).")
    return raga_key, tala_key, sa_hz, sa_midi


def _phrase_blocks(vibhag):
    """Phrase lengths in steps: vibhags, with short ones joined (jhaptal 2+3+2+3 -> 5+5)."""
    blocks, current = [], 0
    for size in vibhag:
        current += size
        if current >= 3:
            blocks.append(current * STEPS)
            current = 0
    if current:
        blocks[-1] += current * STEPS
    return blocks


def _tihai_plan(length):
    """Split `length` steps into phrase + gap + phrase + gap + phrase; returns (phrase, period)."""
    phrase = max(2, length // 4 // 2 * 2)
    return phrase, (length - phrase) // 2


def _nearest_scale_pitch(midi_val, sa_midi, ladder):
    """Map a chord's top MIDI pitch to the nearest in-raga pitch inside [LOWEST, HIGHEST]."""
    rel = int(midi_val) - int(sa_midi)
    candidates = [p for p in ladder if LOWEST <= p <= HIGHEST]
    if not candidates:
        return 0
    return min(candidates, key=lambda p: abs(p - rel))


def generate_improvisation(raga="yaman", cycles=6, bpm=90, sa=DEFAULT_SA, tala="teental",
                           seed=42, density=0.5, adventure=0.5, chords=True):
    """
    Compose the piece and return it as a list of note and chord events (no audio, no files).

    Args:
        raga:      key in HINDUSTANI_RAGAS (the phrasing rules are designed for Yaman)
        cycles:    number of improvised tala cycles, after the scale and before the final Sa
        bpm:       matras per minute (1 matra = 1 quarter note in the score)
        sa:        root note, e.g. "D3", or Hz
        tala:      key in HINDUSTANI_TALAS
        seed:      same seed = same piece (None = a new piece every time)
        density:   0 (few, long notes) to 1 (fast runs)
        adventure: 0 (on the beat, close to home) to 1 (syncopated, wide register, more color chords)
        chords:    if True, intersperse Shakti-inspired guitar chords between melodic lines
    Returns:
        list of dicts: type ('note'|'chord'), swar, note_name, freq, midi, step, steps,
        start_sec, dur_sec, velocity, accent, label, section, slide_from_hz, and chord fields
    """
    raga_key, tala_key, sa_hz, sa_midi = _check_inputs(raga, cycles, bpm, sa, tala, seed, density, adventure)
    raga_info = hr.HINDUSTANI_RAGAS[raga_key]
    scale = _raga_scale(raga_info)
    overrides = raga_info.get("shruti_overrides", {})
    vibhag = ht.HINDUSTANI_TALAS[tala_key]["vibhag"]
    matras = sum(vibhag)
    cycle_steps = matras * STEPS
    vibhag_starts = {sum(vibhag[:i]) * STEPS for i in range(len(vibhag))}
    rng = np.random.default_rng(seed)
    step_sec = 60.0 / bpm / STEPS
    events = []

    raga_pcs = set(scale["names"].keys())
    chord_palette = (
        sc.build_raga_chord_palette(
            raga_pcs, scale["vadi"], sa_midi, sa_hz, sa,
            scale_names=scale["names"], tradition="hindustani",
        )
        if chords else None
    )

    def add_note(step, steps, pitch, accent, energy, section):
        on_sam = step % cycle_steps == 0
        accent = bool(accent or on_sam)
        velocity = 58 + 16 * energy + (26 if accent else 0) + (8 if on_sam else 0) + rng.integers(-3, 4)
        swar = _swar_name(pitch, scale)
        midi_val = sa_midi + pitch
        events.append({
            "type": "note",
            "swar": swar,
            "note_name": sc.midi_to_western_note(midi_val, sa_midi=sa_midi, sa_spec=sa),
            "freq": hr.swar_to_hz(swar, sa_hz, overrides=overrides),
            "midi": midi_val, "step": int(step), "steps": int(steps),
            "start_sec": step * step_sec, "dur_sec": steps * step_sec,
            "velocity": int(velocity), "accent": accent, "label": swar,
            "section": section, "slide_from_hz": None,
        })

    def add_chord(step, steps, chord, accent, energy, section, strum="down"):
        on_sam = step % cycle_steps == 0
        accent = bool(accent or on_sam)
        velocity = 64 + 14 * energy + (18 if accent else 0) + (6 if on_sam else 0) + rng.integers(-3, 4)
        velocity = int(np.clip(velocity, 52, 118))
        events.append(sc.make_chord_event(
            chord, step=step, steps=max(1, int(steps)), step_sec=step_sec,
            velocity=velocity, accent=accent, section=section, strum=strum,
        ))

    def add_phrase(start, groups, notes, energy, section, rest=0):
        """
        Place a phrase on the grid. `rest` = silent steps cut from its last note.
        In the tihai only the first and last note of each repeat are accented, so that its
        three-against-the-tala rhythm stands out.
        """
        step, i = start, 0
        for group in groups:
            for j, steps in enumerate(group):
                # Accent a group's first note if it is off the beat, or starts a group of 3
                # pulses (3 or 6 steps) or a longer figure. Plain notes on the beat stay soft.
                is_last = i == len(notes) - 1
                accent = j == 0 and (step % STEPS != 0 or len(group) > 2
                                     or (len(group) == 2 and sum(group) % 3 == 0))
                if is_last and steps < STEPS:       # a short closing note only leads onwards
                    accent = False
                accent = accent or step % cycle_steps in vibhag_starts
                if section == "tihai":
                    accent = i == 0
                add_note(step, steps - rest if is_last else steps, notes[i], accent, energy, section)
                step, i = step + steps, i + 1
        # Meend: slide into some of the held last notes, if a fretting hand can (max. 4 frets)
        if len(events) > 1 and len(notes) > 1 and events[-1]["steps"] >= 3 and rng.random() < 0.4:
            if abs(notes[-1] - notes[-2]) <= 4:
                events[-1]["slide_from_hz"] = events[-2]["freq"]

    # --- 1. Arohana and avarohana, one note per matra, filling whole cycles ---
    up, down = ([_semitone(s) for s in raga_info[k]] for k in ("arohana", "avarohana"))
    scale_cycles = math.ceil((len(up) + len(down) + 1) / matras)
    scale_steps = scale_cycles * cycle_steps
    # The way down starts on a vibhag if there is room for it
    turns = [c * cycle_steps + v for c in range(scale_cycles) for v in sorted(vibhag_starts)]
    turns = [t for t in turns if len(up) * STEPS < t <= scale_steps - len(down) * STEPS]
    turn = turns[0] if turns else (len(up) + 1) * STEPS
    for start, end, notes, name in ((0, turn, up, "arohana"), (turn, scale_steps, down, "avarohana")):
        for i, pitch in enumerate(notes):
            step = start + i * STEPS
            steps = min(end - step, 4 * STEPS) if i == len(notes) - 1 else STEPS
            add_note(step, steps, pitch, step % cycle_steps in vibhag_starts, 0.3, name)

    # --- 2. Material that returns throughout the piece: motif, refrain (mukhda), tihai ---
    blocks = _phrase_blocks(vibhag)
    syncopation = 0.3 + 0.6 * adventure
    max_rate = min(1.0, 10.0 * step_sec)            # at most 10 notes per second
    pakad, vadi = scale["pakad"], scale["vadi"]

    motif = _make_rhythm(8, min(max_rate, 0.5 + 0.3 * density), 1.0, rng)   # 3+3+2
    motif_shape = _choose_phrase(motif, scale, LOWEST, 9, rng)[1]

    refrain_steps = min(blocks[-1], int(rng.choice([8, 12])))
    count = max(4, refrain_steps // 2 - int(rng.integers(0, 2)))
    refrain = _rhythm_with_count(count, refrain_steps, syncopation, rng)
    # The refrain's landing note is the next sam, so it is one note longer than its rhythm
    refrain_notes = _choose_phrase(refrain + [[1]], scale, LOWEST, 9, rng, landings=[vadi])[0]

    tihai_blocks = 2 if len(blocks) >= 3 else 1
    tihai_steps = sum(blocks[-tihai_blocks:])
    tihai_phrase, tihai_period = _tihai_plan(tihai_steps)
    count = int(np.clip(tihai_phrase // 2 + rng.integers(0, 2), 2, 5))
    tihai = _rhythm_with_count(count, tihai_phrase, syncopation, rng)
    tihai_notes = pakad[-(count + 1):]              # the end of the pakad, which lands on Sa

    # --- 3. The improvised cycles ---
    climax = max(1, round(0.7 * (cycles - 1)))
    sam_note = None                                 # note on which the last cycle's end lands
    last_note, last_shape = 0, None
    last_chord_key = None
    chords_added = 0
    last_block_was_chord = False

    for c in range(cycles):
        energy = 0.1 + 0.9 * c / climax if c <= climax else 1.0 - 0.6 * (c - climax) / (cycles - 1 - climax)
        rate = min(max_rate, (0.2 + 0.65 * energy) * (0.5 + density))
        high = round(7 + energy * (5 + 4 * adventure))
        low = round(LOWEST + 9 * energy)
        is_final = c == cycles - 1
        section = "theme" if c == 0 else "climax" if c == climax else "develop" if c < climax else "return"
        to_climax = c + 1 == climax >= 2 and not is_final
        cycle_start = step = scale_steps + c * cycle_steps

        n_free = len(blocks) - (tihai_blocks if is_final else 1)
        next_start = tihai_notes[0] if is_final else None if to_climax else refrain_notes[0]
        motif_block = n_free - 1 if c == 0 else int(rng.integers(0, n_free)) if n_free > 0 else -1

        b = 0
        if c == 0:                                  # theme: the pakad
            used = 2 if n_free >= 2 else 1
            space = sum(blocks[:used])
            quote = pakad[-(space // 2):]
            half = len(quote) // 2 if used == 2 else 0
            for part, length in zip([quote[:half], quote[half:]] if half else [quote], blocks):
                groups = _rhythm_with_count(len(part), length, syncopation, rng)
                add_phrase(step, groups, part, energy, section, rest=2 if groups[-1][0] >= 4 else 0)
                step += length
            last_note, b = quote[-1], used

        for b in range(b, n_free):                  # development, one phrase per block
            length, rest = blocks[b], 0
            if b == 0:                              # let the note on sam ring first (or bloom as a Shakti chord)
                hold = 8 if length >= 16 and energy < 0.5 else min(4, max(2, length // 2))
                sam_as_chord = (
                    chords and chord_palette is not None and sam_note is not None
                    and (c == climax or chords_added == 0 or rng.random() < (0.48 + 0.16 * adventure))
                )
                if sam_as_chord:
                    role = "tonic" if (c == climax or rng.random() < 0.72) else "color"
                    ch = sc.pick_shakti_chord(
                        chord_palette, rng, prefer_role=role,
                        target_pc=sam_note % 12, allow_borrowed=(c != climax and adventure > 0.35),
                        borrowed_prob=0.22 + 0.18 * adventure, avoid_key=last_chord_key,
                    )
                    if ch is not None:
                        add_chord(step, hold, ch, True, energy, section,
                                  strum="roll" if (hold >= 6 or c == climax) else "down")
                        last_chord_key = ch["key"]
                        chords_added += 1
                    else:
                        add_note(step, hold, sam_note, True, energy, section)
                else:
                    add_note(step, hold, sam_note, True, energy, section)
                last_note, step, length = sam_note, step + hold, length - hold
            elif rng.random() < 0.35:               # start off the beat, after a breath
                step, length = step + 2, length - 2
                if length % 4:                      # keep whole beats for the grouping
                    add_note(step, 2, _step(last_note, -1, scale["down"]) or last_note, True, energy, section)
                    last_note, step, length = _semitone(events[-1]["swar"]), step + 2, length - 2
            following = next_start if b == n_free - 1 else None
            phrase_low = LOWEST if following is not None else low

            # Shakti-inspired chordal punctuation / call-and-response between melodic lines
            can_chord_interlude = (
                chords and chord_palette is not None
                and b != motif_block and length >= 8
                and not last_block_was_chord
                and (c >= 1 or b >= 2)
            )
            interlude_prob = 0.28 + 0.22 * adventure
            if c >= 2 and chords_added < 2:
                interlude_prob = 0.70

            if can_chord_interlude and rng.random() < interlude_prob:
                borrowed_p = 0.34 + 0.36 * adventure
                if length >= 12 and rng.random() < 0.58:
                    # Style A: syncopated McLaughlin chord stab(s), then launch into a melodic answer
                    chord_span = 6 if (length >= 14 and rng.random() < 0.5) else 4
                    ch1 = sc.pick_shakti_chord(
                        chord_palette, rng, prefer_role="color",
                        target_pc=last_note % 12, allow_borrowed=True,
                        borrowed_prob=borrowed_p, avoid_key=last_chord_key,
                    )
                    if ch1 is not None:
                        if chord_span == 6 and rng.random() < 0.65:
                            add_chord(step, 4, ch1, True, energy, section, strum="down")
                            ch2 = sc.pick_shakti_chord(
                                chord_palette, rng, prefer_role="tonic",
                                target_pc=0, allow_borrowed=False, avoid_key=ch1["key"],
                            ) or ch1
                            add_chord(step + 4, 2, ch2, False, energy, section, strum="up")
                            last_chord_key = ch2["key"]
                            last_note = _nearest_scale_pitch(ch2["midis"][-1], sa_midi, scale["down"])
                        else:
                            add_chord(step, chord_span, ch1, True, energy, section, strum="down")
                            last_chord_key = ch1["key"]
                            last_note = _nearest_scale_pitch(ch1["midis"][-1], sa_midi, scale["down"])
                        chords_added += 1
                        step += chord_span
                        length -= chord_span

                    groups = _make_rhythm(length, rate, syncopation, rng)
                    notes, last_shape = _choose_phrase(
                        groups, scale, phrase_low, high, rng, last_note, following,
                        energy=energy, avoid=(last_shape, last_note))
                    if groups[-1][0] >= 4 and rng.random() < 0.55:
                        rest = 2
                    add_phrase(step, groups, notes, energy, section, rest)
                    last_note, step = notes[-1], step + length
                    last_block_was_chord = False
                else:
                    # Style B: 2-chord Shakti call-and-response (color/borrowed -> tonic/color resolution)
                    ch1 = sc.pick_shakti_chord(
                        chord_palette, rng, prefer_role="color",
                        target_pc=last_note % 12, allow_borrowed=True,
                        borrowed_prob=min(0.85, borrowed_p + 0.12), avoid_key=last_chord_key,
                    )
                    ch2 = sc.pick_shakti_chord(
                        chord_palette, rng, prefer_role="tonic" if (ch1 and ch1["outside_raga"]) else "color",
                        target_pc=(following % 12) if following is not None else 0,
                        allow_borrowed=False, avoid_key=ch1["key"] if ch1 else last_chord_key,
                    )
                    if ch1 is not None and ch2 is not None:
                        if length >= 12 and rng.random() < 0.5:
                            # Syncopated Shakti 3-hit comping (e.g. 6 + 2 + rem or 4 + 2 + rem)
                            d1 = 6 if length >= 14 else 4
                            d2 = 2
                            d3 = length - d1 - d2
                            add_chord(step, d1, ch1, True, energy, section, strum="roll")
                            add_chord(step + d1, d2, ch1, False, energy * 0.9, section, strum="up")
                            add_chord(step + d1 + d2, max(2, d3 - (2 if d3 >= 6 else 0)),
                                      ch2, True, energy, section, strum="down")
                        else:
                            d1 = length // 2
                            d2 = length - d1
                            add_chord(step, d1, ch1, True, energy, section, strum="roll" if d1 >= 6 else "down")
                            add_chord(step + d1, max(2, d2 - (2 if d2 >= 6 else 0)),
                                      ch2, True, energy, section, strum="down")
                        last_chord_key = ch2["key"]
                        chords_added += 2
                        last_note = _nearest_scale_pitch(ch2["midis"][-1], sa_midi, scale["down"])
                        step += length
                        last_shape = None
                        last_block_was_chord = True
                    else:
                        groups = _make_rhythm(length, rate, syncopation, rng)
                        notes, last_shape = _choose_phrase(
                            groups, scale, phrase_low, high, rng, last_note, following,
                            energy=energy, avoid=(last_shape, last_note))
                        add_phrase(step, groups, notes, energy, section, rest)
                        last_note, step = notes[-1], step + length
                        last_block_was_chord = False
            elif b == motif_block and length >= 8:   # the motif, then its answer from another note
                n_copies = length // 8
                for k in range(n_copies):
                    groups = motif
                    if k == n_copies - 1:
                        groups = motif[:-1] + [[motif[-1][0] + length - 8 * n_copies]]
                    options = []
                    for landing in range(phrase_low, high + 1):
                        notes = _line_to(landing, motif_shape, groups, scale)
                        if landing % 12 not in scale["names"] or notes is None or min(notes) < LOWEST:
                            continue
                        if max(notes) > HIGHEST or (k == n_copies - 1 and landing % 12 not in scale["rest_notes"]):
                            continue
                        leaps = [abs(notes[0] - last_note)]
                        if following is not None and k == n_copies - 1:
                            leaps.append(abs(landing - following))
                        near = sum(leap + 2 * max(0, leap - 5) for leap in leaps)
                        near += 6 if landing == last_note else 0
                        near += 0.6 * abs(np.mean(notes) - (phrase_low + high) / 2.0)
                        options.append((near + rng.normal(0, 1.5), notes))
                    notes = min(options)[1] if options else _choose_phrase(
                        groups, scale, phrase_low, high, rng, last_note, following, energy=energy)[0]
                    add_phrase(step, groups, notes, energy, section)
                    last_note, step = notes[-1], step + 8
                step += length - 8 * n_copies
                last_shape = None
                last_block_was_chord = False
            else:
                groups = _make_rhythm(length, rate, syncopation, rng)
                notes, last_shape = _choose_phrase(
                    groups, scale, phrase_low, high, rng, last_note, following,
                    energy=energy, avoid=(last_shape, last_note))
                if groups[-1][0] >= 4 and rng.random() < 0.6:
                    rest = 2                        # breathe before the next phrase
                add_phrase(step, groups, notes, energy, section, rest)
                last_note, step = notes[-1], step + length
                last_block_was_chord = False

        # --- The end of the cycle leads to the next sam ---
        if is_final:
            for k in range(3):
                start = cycle_start + cycle_steps - tihai_steps + k * tihai_period
                add_phrase(start, tihai, tihai_notes[:-1], 0.5 + 0.2 * k, "tihai")
                if k < 2:
                    add_note(start + tihai_phrase, tihai_period - tihai_phrase, tihai_notes[-1],
                             True, 0.5 + 0.2 * k, "tihai")
        elif to_climax:                             # climb to taar Sa instead of the refrain
            groups = _make_rhythm(blocks[-1], rate, syncopation, rng)
            notes = _choose_phrase(groups + [[1]], scale, LOWEST, HIGHEST, rng, last_note,
                                   landings=[12], energy=energy, avoid=("fall", "valley", "hover"))[0]
            add_phrase(step, groups, notes[:-1], energy, section)
            sam_note = notes[-1]
        else:
            start = cycle_start + cycle_steps - refrain_steps
            if start - step > 4:                    # let the last note ring, one beat of silence
                events[-1]["steps"] = max(1, start - 4 - events[-1]["step"])
                events[-1]["dur_sec"] = events[-1]["steps"] * step_sec
            add_phrase(start, refrain, refrain_notes[:-1], energy, section)
            sam_note = refrain_notes[-1]

    # --- 4. The final Sa on sam (lush rolled Shakti tonic chord when chords are enabled) ---
    final_step = scale_steps + cycles * cycle_steps
    final_chord = (
        sc.pick_shakti_chord(
            chord_palette, rng, prefer_role="tonic",
            target_pc=0, allow_borrowed=False, avoid_key=None,
        )
        if (chords and chord_palette is not None) else None
    )
    if final_chord is not None:
        add_chord(final_step, 4 * STEPS, final_chord, True, 0.85, "final sam", strum="roll")
    else:
        add_note(final_step, 4 * STEPS, 0, True, 0.8, "final sam")
    return events


def notes_to_text(events, tala="teental"):
    """
    Write the notes as swar text, one line per tala cycle and "|" between vibhags.
    Each matra has four 16ths: ">" = accent, "-" = note held, "_" = silence.
    """
    vibhag = ht.HINDUSTANI_TALAS[tala.lower()]["vibhag"]
    cycle_steps = sum(vibhag) * STEPS
    last = events[-1]["step"] + events[-1]["steps"]
    slots = ["_"] * (math.ceil(last / STEPS) * STEPS)
    for ev in events:
        slots[ev["step"]:ev["step"] + ev["steps"]] = ["-"] * ev["steps"]
        tok = f"[{ev['chord_name']}]" if ev.get("type") == "chord" else ev["swar"]
        slots[ev["step"]] = (">" if ev["accent"] else "") + tok
    sections = {ev["step"] // cycle_steps: ev["section"] for ev in reversed(events)}
    lines = []
    for c in range(math.ceil(len(slots) / cycle_steps)):
        step, parts = c * cycle_steps, []
        for size in vibhag:
            beats = [" ".join(slots[s:s + STEPS]) for s in range(step, step + size * STEPS, STEPS)]
            parts.append("  ".join(b for b in beats if b))
            step += size * STEPS
        lines.append(f"{c + 1:>2} {sections.get(c, ''):<10} " + "  |  ".join(p for p in parts if p))
    return "\n".join(lines)


# ==============================================================================
# 5. GUITAR SYNTHESIS (KARPLUS-STRONG PLUCKED STRING)
# ==============================================================================
def pluck_string(freq, dur_sec, velocity=90, slide_from_hz=None, rng=None):
    """
    One plucked guitar note. A short pluck runs around a delay loop one period long; the loop's
    filter loses a little treble each time, like a real string. Higher velocity = louder, brighter.
    """
    rng = rng or np.random.default_rng(0)
    release = int(0.05 * SR)
    n = int(dur_sec * SR) + release
    force = velocity / 127.0

    # Loop = whole-sample delay + 3-point damping filter (1 sample) + fractional delay. The
    # fraction keeps the pitch exact; its own treble loss is taken off the damping.
    period = SR / freq
    whole = int(period) - 1
    frac = period - 1 - whole
    damping = np.clip(0.6 * 147.0 / freq, 0.3, 0.9) - frac * (1.0 - frac)
    loop = np.convolve([damping / 2, 1 - damping, damping / 2], [1 - frac, frac])
    decay = 10.0 ** (-3.0 / (4.0 * freq))           # fundamental fades by 60 dB in 4 s
    feedback = np.zeros(whole + len(loop))
    feedback[0] = 1.0
    feedback[whole:] = -decay * loop

    # Pluck at 1/7 of the string: a pulse and its reflection, plus a little finger noise
    pluck = np.zeros(n)
    pluck[0], pluck[int(period / 7)] = 1.0, -1.0
    burst = min(n, int(period))
    noise = rng.standard_normal(burst)
    pluck[:burst] += 0.05 * (noise - noise.mean())
    cutoff = 500.0 + 3500.0 * force ** 2
    pole = math.exp(-2.0 * math.pi * cutoff / SR)
    pluck = lfilter([(1 - pole) ** 2], [1, -2 * pole, pole ** 2], pluck)
    note = lfilter([1.0], feedback, pluck)

    if slide_from_hz:
        # Meend: play the note back at a varying speed, gliding from the old pitch to the new
        glide = min(int(0.16 * SR), n // 2)
        curve = np.ones(n)
        s_curve = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0, 1, glide)))
        curve[:glide] = (slide_from_hz / freq) ** (1.0 - s_curve)
        note = np.interp(np.cumsum(curve) - curve[0], np.arange(n), note)

    note[-release:] *= 0.5 * (1.0 + np.cos(np.pi * np.linspace(0, 1, release)))
    # Same loudness for the same velocity, whatever the pitch
    level = np.sqrt(np.mean(note[:int(0.1 * SR)] ** 2)) + 1e-12
    return note / level * 0.2 * force ** 2


def render_guitar(events, sa=DEFAULT_SA, drone=True, has_pa=True, out_file="improvised_raga.wav"):
    """Render note events (from generate_improvisation) to a mono WAV, optionally with tanpura."""
    rng = np.random.default_rng(0)
    total = int((max(e["start_sec"] + e["dur_sec"] for e in events) + 2.0) * SR)
    mix = np.zeros(total)
    for ev in events:
        chord_freqs = ev.get("chord_freqs")
        if chord_freqs:
            strum = ev.get("strum", "down")
            ordered = list(reversed(chord_freqs)) if strum == "up" else list(chord_freqs)
            spread_sec = {"roll": 0.028, "down": 0.014, "up": 0.011}.get(strum, 0.014)
            gain = 0.72 / math.sqrt(len(ordered))
            for k, f in enumerate(ordered):
                # Warm bass, gentle inner strings, clear top melody voice
                if k == len(ordered) - 1:
                    vel_mult = 1.0
                elif k == 0:
                    vel_mult = 0.94
                else:
                    vel_mult = 0.86
                string_vel = int(np.clip(ev["velocity"] * vel_mult, 36, 122))
                offset_sec = k * spread_sec
                dur = max(0.18, ev["dur_sec"] - offset_sec * 0.5)
                note = pluck_string(f, dur, string_vel, None, rng) * gain
                start = int(round((ev["start_sec"] + offset_sec) * SR))
                end = min(total, start + len(note))
                if end > start:
                    mix[start:end] += note[:end - start]
        else:
            note = pluck_string(ev["freq"], ev["dur_sec"], ev["velocity"], ev.get("slide_from_hz"), rng)
            start = int(round(ev["start_sec"] * SR))
            end = min(total, start + len(note))
            if end > start:
                mix[start:end] += note[:end - start]

    # Guitar body (two broad wood/air resonances) and a small room
    body = mix.copy()
    for low, high, gain in ((90, 130, 0.35), (180, 260, 0.25)):
        b, a = butter(1, [low, high], btype="band", fs=SR)
        body += gain * lfilter(b, a, mix)
    t = np.arange(int(0.9 * SR)) / SR
    room = rng.standard_normal(len(t)) * np.exp(-t * 7.0)
    room /= np.sqrt(np.sum(room ** 2))
    mix = body + 0.10 * fftconvolve(body, room)[:total]
    mix /= np.max(np.abs(mix)) + 1e-12

    if drone:
        # The tanpura's middle strings sound an octave below its `sa_hz`; keep them near the guitar's Sa
        sa_hz = hr.parse_root_hz(sa)
        mix += hr._synth_tanpura(total, sa_hz * 2 if sa_hz < 200 else sa_hz, level=0.03, has_pa=has_pa)

    fade = int(1.5 * SR)
    mix[-fade:] *= np.linspace(1.0, 0.0, fade)
    mix = np.tanh(mix / np.max(np.abs(mix)) * 1.12) * 0.90
    wavfile.write(out_file, SR, (mix * 32767).astype(np.int16))
    return out_file


# ==============================================================================
# 6. SCORE (REUSES audio_to_musescore) AND THE ALL-IN-ONE FUNCTION
# ==============================================================================
def _time_signature(tala_key):
    """4/4 bars when the cycle divides into them (teental = 4 bars), else one bar per cycle."""
    matras = ht.HINDUSTANI_TALAS[tala_key]["matras"]
    return (4, 4) if matras % 4 == 0 else (matras, 4)


def _tidy_score(xml_path):
    """
    Adjust the written MusicXML for guitar: guitar clef (sounds an octave lower), visible ties,
    and accents and swar names only where a note is plucked, not on its tied continuation.
    """
    tree = ET.parse(xml_path)
    root = tree.getroot()
    root.find("part-list/score-part/part-name").text = "Guitar"
    ET.SubElement(root.find("part/measure/attributes/clef"), "clef-octave-change").text = "-1"
    for note in root.iter("note"):
        ties = [t.get("type") for t in note.findall("tie")]
        if not ties:
            continue
        if "stop" in ties:
            for extra in note.findall("notations") + note.findall("lyric"):
                note.remove(extra)
        notations = note.find("notations")
        if notations is None:
            notations = ET.Element("notations")
            lyric = note.find("lyric")
            note.insert(len(note) if lyric is None else list(note).index(lyric), notations)
        for kind in ties:
            ET.SubElement(notations, "tied", type=kind)
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="UTF-8", xml_declaration=True)


def improvise_raga(raga="yaman", cycles=6, bpm=90, sa=DEFAULT_SA, tala="teental", seed=42,
                   density=0.5, adventure=0.5, drone=True, chords=True,
                   out_file=None, out_prefix=None):
    """
    Compose, render and notate a piece. See generate_improvisation for the musical controls.

    Args:
        drone:      add a tanpura behind the guitar (.wav only)
        chords:     intersperse Shakti-inspired chords between melodic lines
        out_file:   full path of the .wav (default: in output/music/)
        out_prefix: path without extension for .musicxml and .mid (default: in output/musescore/)
    Returns:
        dict with "wav", "musicxml", "midi" paths, plus "seed", "bpm", "cycles", "note_count",
        "chord_count", "accent_count", "duration_sec" and "events"
    """
    if seed is None:                                # pick one, so the piece can be repeated
        seed = int(np.random.default_rng().integers(1, 1_000_000))
    events = generate_improvisation(raga, cycles, bpm, sa, tala, seed, density, adventure, chords=chords)
    raga_key, tala_key = raga.lower(), tala.lower()

    name = f"improv_{raga_key}_{tala_key}_{bpm:g}bpm_{cycles}cycles_seed{seed}"
    out_file = out_file or os.path.join(MUSIC_DIR, name + ".wav")
    out_prefix = out_prefix or os.path.join(SCORE_DIR, name)
    for path in (out_file, out_prefix):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    raga_info = hr.HINDUSTANI_RAGAS[raga_key]
    has_pa = "P" in raga_info["arohana"] + raga_info["avarohana"]
    render_guitar(events, sa=sa, drone=drone, has_pa=has_pa, out_file=out_file)

    title = f"{raga_info['name']} - improvisation in {ht.HINDUSTANI_TALAS[tala_key]['name']}"
    xml_path = a2m.write_musicxml(events, bpm=bpm, time_sig=_time_signature(tala_key),
                                  title=title, out_xml=out_prefix + ".musicxml")
    _tidy_score(xml_path)
    mid_path = a2m.write_midi(events, bpm=bpm, out_mid=out_prefix + ".mid")
    return {
        "wav": out_file, "musicxml": xml_path, "midi": mid_path,
        "seed": seed, "bpm": bpm, "cycles": cycles, "note_count": len(events),
        "chord_count": sum(1 for e in events if e.get("type") == "chord"),
        "accent_count": sum(e["accent"] for e in events),
        "duration_sec": round(events[-1]["start_sec"] + events[-1]["dur_sec"], 2),
        "events": events,
    }


def _parse_seed(text):
    return None if text.lower() == "random" else int(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Improvise a raga on guitar (.wav, .musicxml & .mid)")
    parser.add_argument("--raga", default="yaman", help="Raga key (default: yaman)")
    parser.add_argument("--cycles", type=int, default=6, help="Improvised tala cycles (default: 6)")
    parser.add_argument("--bpm", type=float, default=90, help="Matras per minute (default: 90)")
    parser.add_argument("--sa", default=DEFAULT_SA, help=f"Root note, A2 to G4 (default: {DEFAULT_SA})")
    parser.add_argument("--tala", default="teental", help="Tala key (default: teental)")
    parser.add_argument("--seed", type=_parse_seed, default=42, help="Whole number, or 'random' (default: 42)")
    parser.add_argument("--density", type=float, default=0.5, help="0 = few long notes, 1 = fast runs")
    parser.add_argument("--adventure", type=float, default=0.5, help="0 = on the beat, 1 = syncopated and wide")
    parser.add_argument("--no-drone", action="store_true", help="Leave out the tanpura")
    parser.add_argument("--no-chords", action="store_true", help="Solo melody only (no Shakti chords)")
    parser.add_argument("--out-file", default=None, help="Path of the .wav")
    parser.add_argument("--out-prefix", default=None, help="Path without extension for .musicxml and .mid")
    args = parser.parse_args()

    try:
        res = improvise_raga(
            args.raga, cycles=args.cycles, bpm=args.bpm, sa=args.sa, tala=args.tala, seed=args.seed,
            density=args.density, adventure=args.adventure, drone=not args.no_drone,
            chords=not args.no_chords, out_file=args.out_file, out_prefix=args.out_prefix,
        )
    except ValueError as err:
        parser.error(str(err))
    print(notes_to_text(res["events"], args.tala))
    print(f"\n{res['note_count']} notes, {res['accent_count']} accented, {res['duration_sec']} s, seed {res['seed']}")
    for kind in ("wav", "musicxml", "midi"):
        print(f"{kind + ':':<10} {res[kind]}")
