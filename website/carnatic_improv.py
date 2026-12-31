"""
carnatic_improv.py — Improvised Carnatic Raga Pieces for Guitar
===============================================================
Adapts the improvisation engine in `code/improvised_raga.py` to work with South Indian
Carnatic ragas (`code/carnatic_ragas.py`) and talas (`code/carnatic_talas.py`), producing
.wav (Karplus-Strong plucked guitar + tambura), .musicxml, and .mid outputs.
"""

import math
import os
import sys
import numpy as np

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_DIR = os.path.join(PROJECT_ROOT, "code")
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

import audio_to_musescore as a2m
import carnatic_ragas as cr
import carnatic_talas as ct
import improvised_raga as ir
import shakti_chords as sc

STEPS = ir.STEPS
LOWEST, HIGHEST = ir.LOWEST, ir.HIGHEST
DEFAULT_SA = ir.DEFAULT_SA

# 16 Carnatic swarasthanas mapped to 12-tone semitones from Sa
CARNATIC_SEMITONES = {
    "S": 0,
    "R1": 1,
    "R2": 2, "G1": 2,
    "R3": 3, "G2": 3,
    "G3": 4,
    "M1": 5,
    "M2": 6,
    "P": 7,
    "D1": 8,
    "D2": 9, "N1": 9,
    "D3": 10, "N2": 10,
    "N3": 11,
}


def _semitone(swara):
    """Carnatic swara token to semitones above Sa: 'G3' -> 4, 'N3.' -> -1, \"S'\" -> 12."""
    octave = {"'": 12, ".": -12}.get(swara[-1], 0)
    return CARNATIC_SEMITONES[swara.rstrip("'.")] + octave


def _carnatic_scale(raga):
    """Extract ladder, swara names, resting notes (jeeva swaras), and sanchara from CARNATIC_RAGAS."""
    def ladder(swaras):
        base = {_semitone(s) for s in swaras}
        below = {p - 12 for p in base if p - 12 < min(base)}
        above = {p + 12 for p in base if p + 12 > max(base)}
        return sorted(base | below | above)

    all_swaras = raga["arohanam"] + raga["avarohanam"]
    names = {_semitone(s) % 12: s.rstrip("'.") for s in all_swaras}

    jeeva = raga.get("jeeva_swaras", [])
    vadi_swara = jeeva[0] if jeeva else "P"
    samvadi_swara = jeeva[1] if len(jeeva) > 1 else "S"

    rest_notes = {
        0: 1.0,
        CARNATIC_SEMITONES[samvadi_swara]: 1.5,
        CARNATIC_SEMITONES[vadi_swara]: 2.0,
    }
    for js in jeeva[2:]:
        rest_notes.setdefault(CARNATIC_SEMITONES[js], 1.3)
    if "P" in names.values():
        rest_notes.setdefault(7, 1.0)

    sanchara_pitches = [_semitone(item[0]) for item in raga["sanchara"]]
    return {
        "up": ladder(raga["arohanam"]),
        "down": ladder(raga["avarohanam"]),
        "names": names,
        "rest_notes": rest_notes,
        "vadi": CARNATIC_SEMITONES[vadi_swara],
        "pakad": sanchara_pitches,
    }


def _check_inputs(raga, cycles, bpm, sa, tala, seed, density, adventure):
    raga_key, tala_key = str(raga).lower(), str(tala).lower()
    if raga_key not in cr.CARNATIC_RAGAS:
        raise ValueError(f"Unknown Carnatic raga '{raga}'. Available: {list(cr.CARNATIC_RAGAS)}")
    if tala_key not in ct.CARNATIC_TALAS:
        raise ValueError(f"Unknown Carnatic tala '{tala}'. Available: {list(ct.CARNATIC_TALAS)}")
    if isinstance(cycles, bool) or not isinstance(cycles, (int, np.integer)) or not 1 <= cycles <= 100:
        raise ValueError(f"cycles must be a whole number from 1 to 100, got {cycles!r}")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or seed < 0):
        raise ValueError(f"seed must be a whole number, 0 or higher (or None), got {seed!r}")
    for name, value, low, high in (("bpm", bpm, 30, 240), ("density", density, 0, 1),
                                   ("adventure", adventure, 0, 1)):
        if isinstance(value, bool) or not isinstance(value, (int, float, np.number)) or not low <= value <= high:
            raise ValueError(f"{name} must be a number from {low} to {high}, got {value!r}")

    sa_hz = cr.parse_shruti_hz(sa)
    if not (math.isfinite(sa_hz) and sa_hz > 0):
        raise ValueError(f"sa must be a note name, kattai, or positive Hz, got {sa!r}")
    # Keep guitar range comfortable (A2..G4); if kattai defaults to octave 4 (e.g. C4), allow down-shift check
    sa_midi = int(round(69 + 12 * math.log2(sa_hz / 440.0)))
    if sa_midi + LOWEST < ir.GUITAR_LOW or sa_midi + HIGHEST > ir.GUITAR_HIGH:
        raise ValueError(
            f"sa={sa!r} puts notes outside the guitar's range. Use A2 to G4 (default {DEFAULT_SA})."
        )
    return raga_key, tala_key, sa_hz, sa_midi


def generate_carnatic_improvisation(raga="kalyani", cycles=6, bpm=90, sa=DEFAULT_SA, tala="adi",
                                    seed=42, density=0.5, adventure=0.5, chords=True):
    """Compose an improvised Carnatic piece using the same musical architecture as improvised_raga.py."""
    raga_key, tala_key, sa_hz, sa_midi = _check_inputs(
        raga, cycles, bpm, sa, tala, seed, density, adventure
    )
    raga_info = cr.CARNATIC_RAGAS[raga_key]
    scale = _carnatic_scale(raga_info)
    tala_info = ct.CARNATIC_TALAS[tala_key]
    grouping = list(tala_info["grouping"])
    aksharas = sum(grouping)
    cycle_steps = aksharas * STEPS
    anga_starts = {sum(grouping[:i]) * STEPS for i in range(len(grouping))}
    rng = np.random.default_rng(seed)
    step_sec = 60.0 / bpm / STEPS
    events = []

    raga_pcs = set(scale["names"].keys())
    chord_palette = (
        sc.build_raga_chord_palette(
            raga_pcs, scale["vadi"], sa_midi, sa_hz, sa,
            scale_names=scale["names"], tradition="carnatic",
        )
        if chords else None
    )

    def add_note(step, steps, pitch, accent, energy, section):
        on_sam = step % cycle_steps == 0
        accent = bool(accent or on_sam)
        velocity = 58 + 16 * energy + (26 if accent else 0) + (8 if on_sam else 0) + rng.integers(-3, 4)
        swar = ir._swar_name(pitch, scale)
        midi_val = sa_midi + pitch
        events.append({
            "type": "note",
            "swar": swar,
            "note_name": sc.midi_to_western_note(midi_val, sa_midi=sa_midi, sa_spec=sa),
            "freq": cr.swara_to_hz(swar, sa_hz),
            "midi": midi_val,
            "step": int(step),
            "steps": int(steps),
            "start_sec": step * step_sec,
            "dur_sec": steps * step_sec,
            "velocity": int(velocity),
            "accent": accent,
            "label": swar,
            "section": section,
            "slide_from_hz": None,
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
        step, i = start, 0
        for group in groups:
            for j, steps in enumerate(group):
                is_last = i == len(notes) - 1
                accent = j == 0 and (
                    step % STEPS != 0 or len(group) > 2
                    or (len(group) == 2 and sum(group) % 3 == 0)
                )
                if is_last and steps < STEPS:
                    accent = False
                accent = accent or step % cycle_steps in anga_starts
                if section == "korvai":
                    accent = i == 0
                add_note(step, max(1, steps - rest) if is_last else steps, notes[i], accent, energy, section)
                step, i = step + steps, i + 1
        if len(events) > 1 and len(notes) > 1 and events[-1]["steps"] >= 3 and rng.random() < 0.45:
            if abs(notes[-1] - notes[-2]) <= 4:
                events[-1]["slide_from_hz"] = events[-2]["freq"]

    # --- 1. Arohanam & Avarohanam ---
    up = [_semitone(s) for s in raga_info["arohanam"]]
    down = [_semitone(s) for s in raga_info["avarohanam"]]
    scale_cycles = math.ceil((len(up) + len(down) + 1) / aksharas)
    scale_steps = scale_cycles * cycle_steps
    turns = [c * cycle_steps + v for c in range(scale_cycles) for v in sorted(anga_starts)]
    turns = [t for t in turns if len(up) * STEPS < t <= scale_steps - len(down) * STEPS]
    turn = turns[0] if turns else (len(up) + 1) * STEPS
    for start, end, notes, name in ((0, turn, up, "arohanam"), (turn, scale_steps, down, "avarohanam")):
        for i, pitch in enumerate(notes):
            step = start + i * STEPS
            steps = min(end - step, 4 * STEPS) if i == len(notes) - 1 else STEPS
            add_note(step, steps, pitch, step % cycle_steps in anga_starts, 0.3, name)

    # --- 2. Recurring material: motif, refrain (eduppu/pallavi lead), korvai/tihai ---
    blocks = ir._phrase_blocks(grouping)
    # For very short 1-block talas (e.g., Tisra Eka = 3 beats), split into 2+1 beats for phrasing
    if len(blocks) == 1 and blocks[0] >= 8:
        blocks = [blocks[0] - 4, 4]
    syncopation = 0.3 + 0.6 * adventure
    max_rate = min(1.0, 10.0 * step_sec)
    pakad, vadi = scale["pakad"], scale["vadi"]

    motif_len = min(8, max(4, blocks[0]))
    motif = ir._make_rhythm(motif_len, min(max_rate, 0.5 + 0.3 * density), 1.0, rng)
    motif_shape = ir._choose_phrase(motif, scale, LOWEST, 9, rng)[1]

    refrain_steps = min(blocks[-1], int(rng.choice([8, 12]))) if blocks[-1] >= 8 else blocks[-1]
    count = max(2, min(refrain_steps, refrain_steps // 2 - int(rng.integers(0, 2))))
    refrain = ir._rhythm_with_count(count, refrain_steps, syncopation, rng)
    refrain_notes = ir._choose_phrase(refrain + [[1]], scale, LOWEST, 9, rng, landings=[vadi])[0]

    korvai_blocks = 2 if len(blocks) >= 3 else 1
    korvai_steps = sum(blocks[-korvai_blocks:])
    korvai_phrase, korvai_period = ir._tihai_plan(korvai_steps)
    count = int(np.clip(korvai_phrase // 2 + rng.integers(0, 2), 2, max(2, min(5, korvai_phrase))))
    korvai = ir._rhythm_with_count(count, korvai_phrase, syncopation, rng)
    if len(pakad) >= count + 1:
        korvai_notes = pakad[-(count + 1):]
    else:
        korvai_notes = ir._choose_phrase(korvai + [[1]], scale, LOWEST, 12, rng, landings=[0])[0]

    # --- 3. Improvised cycles (kalpanaswaram + Shakti guitar interplay) ---
    climax = max(1, round(0.7 * (cycles - 1)))
    sam_note = None
    last_note, last_shape = 0, None
    last_chord_key = None
    chords_added = 0
    last_block_was_chord = False

    for c in range(cycles):
        energy = (
            0.1 + 0.9 * c / climax
            if c <= climax
            else 1.0 - 0.6 * (c - climax) / max(1, cycles - 1 - climax)
        )
        rate = min(max_rate, (0.2 + 0.65 * energy) * (0.5 + density))
        high = round(7 + energy * (5 + 4 * adventure))
        low = round(LOWEST + 9 * energy)
        is_final = c == cycles - 1
        section = "sanchara" if c == 0 else "climax" if c == climax else "develop" if c < climax else "return"
        to_climax = c + 1 == climax >= 2 and not is_final
        cycle_start = step = scale_steps + c * cycle_steps

        n_free = max(0, len(blocks) - (korvai_blocks if is_final else 1))
        next_start = korvai_notes[0] if is_final else None if to_climax else refrain_notes[0]
        motif_block = (n_free - 1 if c == 0 else int(rng.integers(0, n_free))) if n_free > 0 else -1

        b = 0
        if c == 0 and n_free > 0:
            used = 2 if n_free >= 2 else 1
            space = sum(blocks[:used])
            quote = pakad[-max(2, min(len(pakad), space // 2)):]
            half = len(quote) // 2 if used == 2 and len(quote) >= 4 else 0
            parts = [quote[:half], quote[half:]] if half else [quote]
            for part, length in zip(parts, blocks):
                groups = ir._rhythm_with_count(len(part), length, syncopation, rng)
                add_phrase(step, groups, part, energy, section, rest=2 if groups[-1][0] >= 4 else 0)
                step += length
            last_note, b = quote[-1], len(parts)

        for b in range(b, n_free):
            length, rest = blocks[b], 0
            if b == 0 and sam_note is not None:
                hold = 8 if length >= 16 and energy < 0.5 else min(4, max(2, length // 2))
                if length - hold >= 2:
                    sam_as_chord = (
                        chords and chord_palette is not None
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
            elif b > 0 and length >= 6 and rng.random() < 0.35:
                step, length = step + 2, length - 2
                if length % 4 and length >= 4:
                    prev_step = ir._step(last_note, -1, scale["down"]) or last_note
                    add_note(step, 2, prev_step, True, energy, section)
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
                            last_note = ir._nearest_scale_pitch(ch2["midis"][-1], sa_midi, scale["down"])
                        else:
                            add_chord(step, chord_span, ch1, True, energy, section, strum="down")
                            last_chord_key = ch1["key"]
                            last_note = ir._nearest_scale_pitch(ch1["midis"][-1], sa_midi, scale["down"])
                        chords_added += 1
                        step += chord_span
                        length -= chord_span

                    groups = ir._make_rhythm(length, rate, syncopation, rng)
                    notes, last_shape = ir._choose_phrase(
                        groups, scale, phrase_low, high, rng, last_note, following,
                        energy=energy, avoid=(last_shape, last_note),
                    )
                    if groups[-1][0] >= 4 and rng.random() < 0.55:
                        rest = 2
                    add_phrase(step, groups, notes, energy, section, rest)
                    last_note, step = notes[-1], step + length
                    last_block_was_chord = False
                else:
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
                        last_note = ir._nearest_scale_pitch(ch2["midis"][-1], sa_midi, scale["down"])
                        step += length
                        last_shape = None
                        last_block_was_chord = True
                    else:
                        groups = ir._make_rhythm(length, rate, syncopation, rng)
                        notes, last_shape = ir._choose_phrase(
                            groups, scale, phrase_low, high, rng, last_note, following,
                            energy=energy, avoid=(last_shape, last_note),
                        )
                        add_phrase(step, groups, notes, energy, section, rest)
                        last_note, step = notes[-1], step + length
                        last_block_was_chord = False
            elif b == motif_block and length >= motif_len:
                n_copies = length // motif_len
                for k in range(n_copies):
                    groups = motif
                    if k == n_copies - 1:
                        groups = motif[:-1] + [[motif[-1][0] + length - motif_len * n_copies]]
                    options = []
                    for landing in range(phrase_low, high + 1):
                        notes = ir._line_to(landing, motif_shape, groups, scale)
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
                    if options:
                        notes = min(options)[1]
                    else:
                        notes = ir._choose_phrase(groups, scale, phrase_low, high, rng, last_note, following, energy=energy)[0]
                    add_phrase(step, groups, notes, energy, section)
                    last_note, step = notes[-1], step + motif_len
                step += length - motif_len * n_copies
                last_shape = None
                last_block_was_chord = False
            else:
                groups = ir._make_rhythm(length, rate, syncopation, rng)
                notes, last_shape = ir._choose_phrase(
                    groups, scale, phrase_low, high, rng, last_note, following,
                    energy=energy, avoid=(last_shape, last_note),
                )
                if groups[-1][0] >= 4 and rng.random() < 0.6:
                    rest = 2
                add_phrase(step, groups, notes, energy, section, rest)
                last_note, step = notes[-1], step + length
                last_block_was_chord = False

        # --- Cycle ending leading to next samam ---
        if is_final:
            for k in range(3):
                start = cycle_start + cycle_steps - korvai_steps + k * korvai_period
                add_phrase(start, korvai, korvai_notes[:-1], 0.5 + 0.2 * k, "korvai")
                if k < 2:
                    gap = max(1, korvai_period - korvai_phrase)
                    add_note(start + korvai_phrase, gap, korvai_notes[-1], True, 0.5 + 0.2 * k, "korvai")
        elif to_climax:
            groups = ir._make_rhythm(blocks[-1], rate, syncopation, rng)
            notes = ir._choose_phrase(
                groups + [[1]], scale, LOWEST, HIGHEST, rng, last_note,
                landings=[12], energy=energy, avoid=("fall", "valley", "hover"),
            )[0]
            add_phrase(step, groups, notes[:-1], energy, section)
            sam_note = notes[-1]
        else:
            start = cycle_start + cycle_steps - refrain_steps
            if events and start - step > 4:
                events[-1]["steps"] = max(1, start - 4 - events[-1]["step"])
                events[-1]["dur_sec"] = events[-1]["steps"] * step_sec
            add_phrase(start, refrain, refrain_notes[:-1], energy, section)
            sam_note = refrain_notes[-1]

    # --- 4. Final Sa on Samam (lush rolled Shakti tonic chord when chords are enabled) ---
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


def notes_to_text_carnatic(events, tala="adi"):
    """Format Carnatic swar events into cycle-by-cycle text separated by tala angas."""
    grouping = ct.CARNATIC_TALAS[tala.lower()]["grouping"]
    cycle_steps = sum(grouping) * STEPS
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
        for size in grouping:
            beats = [" ".join(slots[s:s + STEPS]) for s in range(step, step + size * STEPS, STEPS)]
            parts.append("  ".join(b for b in beats if b))
            step += size * STEPS
        lines.append(f"{c + 1:>2} {sections.get(c, ''):<10} " + "  |  ".join(p for p in parts if p))
    return "\n".join(lines)


def improvise_carnatic_raga(raga="kalyani", cycles=6, bpm=90, sa=DEFAULT_SA, tala="adi",
                            seed=42, density=0.5, adventure=0.5, drone=True, chords=True,
                            out_file=None, out_prefix=None):
    """Compose, render (.wav) and notate (.musicxml, .mid) a Carnatic improvised piece."""
    if seed is None:
        seed = int(np.random.default_rng().integers(1, 1_000_000))
    events = generate_carnatic_improvisation(
        raga, cycles, bpm, sa, tala, seed, density, adventure, chords=chords
    )
    raga_key, tala_key = raga.lower(), tala.lower()

    name = f"improv_carnatic_{raga_key}_{tala_key}_{bpm:g}bpm_{cycles}cycles_seed{seed}"
    out_file = out_file or os.path.join(ir.MUSIC_DIR, name + ".wav")
    out_prefix = out_prefix or os.path.join(ir.SCORE_DIR, name)
    for path in (out_file, out_prefix):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    raga_info = cr.CARNATIC_RAGAS[raga_key]
    has_pa = "P" in raga_info["arohanam"] + raga_info["avarohanam"]
    sa_hz = cr.parse_shruti_hz(sa)
    ir.render_guitar(events, sa=sa_hz, drone=drone, has_pa=has_pa, out_file=out_file)

    aksharas = ct.CARNATIC_TALAS[tala_key]["aksharas"]
    time_sig = (4, 4) if aksharas % 4 == 0 else (aksharas, 4)
    title = f"{raga_info['name']} - improvisation in {ct.CARNATIC_TALAS[tala_key]['name']}"
    xml_path = a2m.write_musicxml(events, bpm=bpm, time_sig=time_sig,
                                  title=title, out_xml=out_prefix + ".musicxml")
    ir._tidy_score(xml_path)
    mid_path = a2m.write_midi(events, bpm=bpm, out_mid=out_prefix + ".mid")

    return {
        "wav": out_file,
        "musicxml": xml_path,
        "midi": mid_path,
        "seed": seed,
        "bpm": bpm,
        "cycles": cycles,
        "note_count": len(events),
        "chord_count": sum(1 for e in events if e.get("type") == "chord"),
        "accent_count": sum(e["accent"] for e in events),
        "duration_sec": round(events[-1]["start_sec"] + events[-1]["dur_sec"], 2),
        "events": events,
    }
