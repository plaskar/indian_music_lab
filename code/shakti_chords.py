"""
shakti_chords.py — Shakti-Inspired Modal Harmony, Western Pitch Spelling & Guitar Voicings
==========================================================================================
Provides:
  1. Key/raga-aware Western note spelling (e.g. D3, F#3, G#3, Bb3, C#4) from MIDI + Sa root.
  2. A curated library of acoustic guitar chord voicings inspired by John McLaughlin's
     playing in Shakti (pedal-anchored slash chords, Lydian/Phrygian/Dorian colors,
     quartal voicings, and tasteful outside-the-raga modal-interchange chords).
  3. An ergonomic 6-string guitar chord fingering solver (distinct strings, <= 4 fret span,
     open-string preference) so every generated chord is genuinely playable on guitar.
"""

import re

# Standard 6-string guitar tuning: string 1 (high e) down to string 6 (low E)
STANDARD_TUNING = (
    ("e", 64),  # String 1: E4
    ("B", 59),  # String 2: B3
    ("G", 55),  # String 3: G3
    ("D", 50),  # String 4: D3
    ("A", 45),  # String 5: A2
    ("E", 40),  # String 6: E2
)

_LETTERS = ("C", "D", "E", "F", "G", "A", "B")
_LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SHARP_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_FLAT_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")

# Relative semitone (0..11) -> canonical diatonic letter offset from Sa (0..6)
_REL_TO_DEGREE = (0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6)
_FLAT_DEGREES = frozenset({1, 3, 8, 10})
_AWKWARD_ENHARMONICS = frozenset({("E", 1), ("B", 1), ("F", -1), ("C", -1)})

# Chromatic fallback swar labels when a borrowed chord tone lies outside the raga
HINDUSTANI_CHROMATIC_SWARS = ("S", "r", "R", "g", "G", "m", "M", "P", "d", "D", "n", "N")
CARNATIC_CHROMATIC_SWARS = ("S", "R1", "R2", "G2", "G3", "M1", "M2", "P", "D1", "D2", "N2", "N3")


# ==============================================================================
# 1. WESTERN NOTE SPELLING (RAGA & ROOT-AWARE)
# ==============================================================================
def _parse_sa_letter(sa_spec, sa_midi):
    """Extract the diatonic letter index (0=C..6=B) of the chosen Sa root."""
    if isinstance(sa_spec, str):
        m = re.match(r"^\s*([A-Ga-g])", sa_spec)
        if m:
            letter = m.group(1).upper()
            return _LETTERS.index(letter)
    # Fallback from MIDI pitch class
    name = _SHARP_NAMES[int(sa_midi) % 12]
    return _LETTERS.index(name[0])


def pitch_class_name(midi_note, sa_midi=50, sa_spec=None):
    """
    Spell a MIDI note's pitch class in clean Western notation relative to Sa,
    e.g. for Sa=D3: 54 -> 'F#', 56 -> 'G#', 51 -> 'Eb', 58 -> 'Bb'.
    Avoids double accidentals and awkward white-key enharmonics (E#, B#, Cb, Fb).
    """
    pc = int(midi_note) % 12
    rel = (int(midi_note) - int(sa_midi)) % 12
    sa_letter_idx = _parse_sa_letter(sa_spec, sa_midi)

    deg = _REL_TO_DEGREE[rel]
    target_letter = _LETTERS[(sa_letter_idx + deg) % 7]
    nat_pc = _LETTER_PC[target_letter]
    alter = (pc - nat_pc + 6) % 12 - 6

    if alter in (-1, 0, 1) and (target_letter, alter) not in _AWKWARD_ENHARMONICS:
        acc = "#" if alter == 1 else ("b" if alter == -1 else "")
        return target_letter + acc

    # Clean chromatic fallback for sharp roots like C# or D#
    if rel in _FLAT_DEGREES:
        return _FLAT_NAMES[pc]
    return _SHARP_NAMES[pc]


def midi_to_western_note(midi_note, sa_midi=50, sa_spec=None, include_octave=True):
    """Convert a MIDI integer to a Western note string like 'D3', 'F#3', 'Bb3'."""
    name = pitch_class_name(midi_note, sa_midi=sa_midi, sa_spec=sa_spec)
    if not include_octave:
        return name
    octave = (int(midi_note) // 12) - 1
    return f"{name}{octave}"


def chromatic_swar_name(semitone_from_sa, scale_names=None, tradition="hindustani"):
    """
    Convert any semitone offset from Sa (even outside the raga) to a swar token
    with octave suffix ('.' low, '' mid, "'" high).
    """
    pc = int(semitone_from_sa) % 12
    oct_idx = int(semitone_from_sa) // 12
    if scale_names and pc in scale_names:
        base = scale_names[pc]
    else:
        table = CARNATIC_CHROMATIC_SWARS if tradition == "carnatic" else HINDUSTANI_CHROMATIC_SWARS
        base = table[pc]
    suffix = "." if oct_idx < 0 else ("'" if oct_idx > 0 else "")
    return base + suffix


# ==============================================================================
# 2. ERGONOMIC 6-STRING GUITAR CHORD FINGERING SOLVER
# ==============================================================================
def find_chord_voicing(midis, tuning=STANDARD_TUNING, max_fret=15, max_span=4, anchor_fret=3):
    """
    Find a playable 6-string guitar fingering for a sorted list of MIDI pitches.

    Rules:
      - Every pitch is assigned to a distinct string.
      - Higher pitches sit on higher-pitched strings (strictly decreasing string_idx).
      - All fretted (non-open) notes fit within `max_span` frets (default 4).
      - Prefers open strings, comfortable lower-mid neck, and proximity to `anchor_fret`.

    Returns:
        list of (string_idx, fret) sorted from lowest pitch to highest pitch,
        or None if no playable fingering exists.
    """
    sorted_midis = sorted(int(m) for m in midis)
    n = len(sorted_midis)
    if n == 0 or n > len(tuning):
        return None

    # Candidate strings per pitch
    per_note = []
    for m in sorted_midis:
        opts = []
        for s_idx, (_, open_midi) in enumerate(tuning):
            fret = m - open_midi
            if 0 <= fret <= max_fret:
                opts.append((s_idx, fret))
        if not opts:
            return None
        per_note.append(opts)

    best = None
    best_cost = float("inf")

    def backtrack(idx, prev_s_idx, chosen):
        nonlocal best, best_cost
        if idx == n:
            fretted = [f for _, f in chosen if f > 0]
            span = (max(fretted) - min(fretted)) if fretted else 0
            if span > max_span:
                return
            avg_fret = (sum(fretted) / len(fretted)) if fretted else 0.0
            open_bonus = -0.65 * sum(1 for _, f in chosen if f == 0)
            # Small penalty for skipping strings inside the chord
            s_indices = [s for s, _ in chosen]
            gaps = sum(max(0, s_indices[k] - s_indices[k + 1] - 1) for k in range(n - 1))
            cost = (
                0.30 * avg_fret
                + 0.70 * span
                + 0.25 * abs(avg_fret - anchor_fret)
                + 0.45 * gaps
                + open_bonus
            )
            if avg_fret > 9:
                cost += 0.6 * (avg_fret - 9)
            if cost < best_cost:
                best_cost = cost
                best = list(chosen)
            return

        for s_idx, fret in per_note[idx]:
            # Lower pitches must be on higher string indices (5=low E down to 0=high e)
            if prev_s_idx is not None and s_idx >= prev_s_idx:
                continue
            chosen.append((s_idx, fret))
            # Prune early if fretted span already exceeds max_span
            fretted = [f for _, f in chosen if f > 0]
            if not fretted or (max(fretted) - min(fretted)) <= max_span:
                backtrack(idx + 1, s_idx, chosen)
            chosen.pop()

    backtrack(0, None, [])
    return best


# ==============================================================================
# 3. SHAKTI-INSPIRED CHORD VOCABULARY
# ==============================================================================
# Each entry:
#   key:       internal identifier
#   intervals: tuple of semitones above chord_root (Sa, or Sa-12 if Sa >= A3)
#   role:      "tonic" (anchors sam/ending), "color" (modal movement), "borrowed" (fusion lift)
#   fmt:       symbol builder: ("root", suffix) or ("slash", upper_semitone, upper_suffix)
#              or ("offset", root_semitone, suffix)
#   hint:      short musical description
_SHAKTI_TEMPLATES = [
    # --- Radiant Major / Lydian / Kalyan (Yaman, Kalyani, Shankarabharanam, Bhupali, Mohanam, Hamsadhwani) ---
    {
        "key": "maj7_s11",
        "intervals": (0, 6, 11, 16),
        "role": "tonic",
        "fmt": ("root", "maj7#11"),
        "hint": "Lydian tonic shimmer (Yaman / Kalyani)",
    },
    {
        "key": "II_over_I",
        "intervals": (0, 6, 9, 14),
        "role": "color",
        "fmt": ("slash", 2, ""),
        "hint": "McLaughlin Lydian slash triad (II/I)",
    },
    {
        "key": "maj7",
        "intervals": (0, 7, 11, 16),
        "role": "tonic",
        "fmt": ("root", "maj7"),
        "hint": "Warm major 7th tonic",
    },
    {
        "key": "add9",
        "intervals": (0, 4, 7, 14),
        "role": "tonic",
        "fmt": ("root", "add9"),
        "hint": "Open acoustic major add9",
    },
    {
        "key": "6_9",
        "intervals": (0, 4, 9, 14),
        "role": "tonic",
        "fmt": ("root", "6/9"),
        "hint": "Pentatonic 6/9 (Bhupali / Mohanam)",
    },
    {
        "key": "V_over_I",
        "intervals": (0, 7, 11, 14),
        "role": "color",
        "fmt": ("slash", 7, ""),
        "hint": "Fifth triad over Sa pedal (V/I)",
    },
    {
        "key": "IV6_over_I",
        "intervals": (0, 5, 9, 14),
        "role": "color",
        "fmt": ("slash", 5, "6"),
        "hint": "Subdominant 6th shimmer over Sa pedal (IV6/I)",
    },
    {
        "key": "iii7",
        "intervals": (4, 7, 11, 14),
        "role": "color",
        "fmt": ("offset", 4, "m7"),
        "hint": "Mediant minor 7th color",
    },
    {
        "key": "vi7",
        "intervals": (9, 12, 16, 19),
        "role": "color",
        "fmt": ("offset", 9, "m7"),
        "hint": "Relative minor 7th color",
    },
    {
        "key": "dom9",
        "intervals": (0, 4, 10, 14),
        "role": "color",
        "fmt": ("root", "9"),
        "hint": "Mixolydian dominant 9th (Kambhoji / Desh)",
    },

    # --- Open / Quartal / Universal Shakti Pedal Chords ---
    {
        "key": "sus2",
        "intervals": (0, 7, 12, 14),
        "role": "tonic",
        "fmt": ("root", "sus2"),
        "hint": "Open resonant sus2",
    },
    {
        "key": "sus4",
        "intervals": (0, 5, 7, 12),
        "role": "color",
        "fmt": ("root", "sus4"),
        "hint": "Suspended fourth pedal",
    },
    {
        "key": "bVII_over_I",
        "intervals": (0, 5, 10, 14),
        "role": "color",
        "fmt": ("slash", 10, ""),
        "hint": "Signature Shakti quartal / bVII over Sa",
    },
    {
        "key": "vm7_over_I",
        "intervals": (0, 7, 10, 14),
        "role": "color",
        "fmt": ("root", "9sus4"),
        "hint": "Floating modal 9sus4",
    },

    # --- Soulful Minor / Dorian / Aeolian / Malkauns ---
    {
        "key": "m7",
        "intervals": (0, 7, 10, 15),
        "role": "tonic",
        "fmt": ("root", "m7"),
        "hint": "Minor 7th tonic",
    },
    {
        "key": "m9",
        "intervals": (0, 3, 10, 14),
        "role": "tonic",
        "fmt": ("root", "m9"),
        "hint": "Dorian / Aeolian minor 9th",
    },
    {
        "key": "m11",
        "intervals": (0, 5, 10, 15),
        "role": "tonic",
        "fmt": ("root", "m11"),
        "hint": "Modal quartal minor 11th (Malkauns / Bhimpalasi)",
    },
    {
        "key": "m_add9",
        "intervals": (0, 3, 7, 14),
        "role": "tonic",
        "fmt": ("root", "m(add9)"),
        "hint": "Deep minor add9 (Darbari / Kharaharapriya)",
    },
    {
        "key": "IV_over_I",
        "intervals": (0, 5, 9, 12),
        "role": "color",
        "fmt": ("slash", 5, ""),
        "hint": "Dorian IV triad over Sa pedal",
    },
    {
        "key": "bVI_over_I",
        "intervals": (0, 8, 12, 15),
        "role": "color",
        "fmt": ("slash", 8, ""),
        "hint": "Aeolian / Malkauns bVI over Sa",
    },
    {
        "key": "iv7_over_I",
        "intervals": (0, 5, 8, 15),
        "role": "color",
        "fmt": ("slash", 5, "m7"),
        "hint": "Minor subdominant 7th over Sa",
    },
    {
        "key": "m_maj7",
        "intervals": (0, 3, 7, 11),
        "role": "borrowed",
        "fmt": ("root", "m(maj7)"),
        "hint": "Melodic-minor jazz-fusion color",
    },

    # --- Phrygian / Bhairav / Mayamalavagowla / Bhairavi / Todi / Marwa / Charukesi ---
    {
        "key": "bII_over_I",
        "intervals": (0, 5, 8, 13),
        "role": "color",
        "fmt": ("slash", 1, ""),
        "hint": "Phrygian / Bhairav bII triad over Sa",
    },
    {
        "key": "bIImaj7",
        "intervals": (1, 5, 8, 12),
        "role": "color",
        "fmt": ("offset", 1, "maj7"),
        "hint": "Haunting Phrygian bIImaj7",
    },
    {
        "key": "I_b9",
        "intervals": (0, 4, 7, 13),
        "role": "tonic",
        "fmt": ("root", "(b9)"),
        "hint": "Bhairav / Mayamalavagowla tonic",
    },
    {
        "key": "maj7_b9",
        "intervals": (0, 4, 11, 13),
        "role": "tonic",
        "fmt": ("root", "maj7(b9)"),
        "hint": "Mystical Marwa / Bhairav tonic",
    },
    {
        "key": "iv_over_I",
        "intervals": (0, 5, 8, 12),
        "role": "color",
        "fmt": ("slash", 5, "m"),
        "hint": "Poignant minor subdominant over Sa (iv/I)",
    },
    {
        "key": "marwa_13s11",
        "intervals": (0, 6, 9, 16),
        "role": "tonic",
        "fmt": ("root", "13#11"),
        "hint": "Lydian / Marwa no-5th color chord",
    },
    {
        "key": "marwa_6b9",
        "intervals": (0, 4, 9, 13),
        "role": "color",
        "fmt": ("root", "6(b9)"),
        "hint": "Marwa characteristic komal-Re / Dha voicing",
    },
    {
        "key": "open5",
        "intervals": (0, 7, 12),
        "role": "tonic",
        "fmt": ("root", "5"),
        "hint": "Pure Sa-Pa open drone chord",
    },
]


def _format_chord_symbol(fmt, chord_root_midi, sa_midi, sa_spec):
    """Format a Western chord symbol like 'Dmaj7#11', 'E/D', 'Gm/D', 'Dm9'."""
    kind = fmt[0]
    root_name = pitch_class_name(chord_root_midi, sa_midi=sa_midi, sa_spec=sa_spec)
    if kind == "root":
        return f"{root_name}{fmt[1]}"
    if kind == "slash":
        _, upper_off, upper_suf = fmt
        upper_name = pitch_class_name(chord_root_midi + upper_off, sa_midi=sa_midi, sa_spec=sa_spec)
        return f"{upper_name}{upper_suf}/{root_name}"
    if kind == "offset":
        _, off, suf = fmt
        name = pitch_class_name(chord_root_midi + off, sa_midi=sa_midi, sa_spec=sa_spec)
        return f"{name}{suf}"
    return root_name


def _realize_chord(tmpl, chord_root_midi, sa_midi, sa_hz, sa_spec, scale_names, tradition,
                   raga_pcs, vadi_pc, anchor_fret=3):
    """
    Build a concrete, playable guitar chord dict from a template, or return None if
    unplayable on standard guitar tuning.
    """
    intervals = list(tmpl["intervals"])
    midis = [chord_root_midi + iv for iv in intervals]

    fingering = find_chord_voicing(midis, anchor_fret=anchor_fret)
    if fingering is None:
        # Try octave-adjusting the root or lifting all notes by +12/-12 if near range boundary
        for shift in (12, -12):
            shifted = [m + shift for m in midis]
            if min(shifted) >= 40 and max(shifted) <= 79:
                fg = find_chord_voicing(shifted, anchor_fret=anchor_fret)
                if fg is not None:
                    midis = shifted
                    fingering = fg
                    break
    if fingering is None:
        return None

    pcs = {iv % 12 for iv in intervals}
    outside_pcs = pcs - raga_pcs
    outside_raga = len(outside_pcs) > 0

    # Use 12-TET relative to sa_hz so chords ring cleanly in tune on fretted guitar strings
    freqs = [sa_hz * (2.0 ** ((m - sa_midi) / 12.0)) for m in midis]
    notes = [midi_to_western_note(m, sa_midi=sa_midi, sa_spec=sa_spec) for m in midis]
    swars = [chromatic_swar_name(m - sa_midi, scale_names=scale_names, tradition=tradition) for m in midis]
    symbol = _format_chord_symbol(tmpl["fmt"], chord_root_midi, sa_midi, sa_spec)

    # Role classification: if template uses outside notes, mark as "borrowed"
    role = "borrowed" if outside_raga else tmpl["role"]

    return {
        "key": tmpl["key"],
        "chord_name": symbol,
        "chord_role": role,
        "outside_raga": outside_raga,
        "outside_count": len(outside_pcs),
        "has_vadi": vadi_pc in pcs,
        "pcs": pcs,
        "midis": midis,
        "freqs": freqs,
        "notes": notes,
        "swars": swars,
        "fingering": fingering,
        "hint": tmpl["hint"],
    }


def build_raga_chord_palette(raga_pcs, vadi_pc, sa_midi, sa_hz, sa_spec,
                             scale_names=None, tradition="hindustani"):
    """
    Build a raga-specific Shakti chord palette split into three musical pools:
      - 'tonic':    in-raga tonic/pedal chords (anchor sam & final resolution)
      - 'color':    in-raga modal movement & slash chords
      - 'borrowed': Shakti-style jazz/modal-interchange chords (1-2 notes outside the raga)
                    that still blend naturally over the Sa/Pa drone!

    Every chord in the palette is verified playable on a standard 6-string guitar.
    """
    raga_pcs = set(raga_pcs)
    # Keep guitar chords in the resonant acoustic body register (E2..G3 root)
    chord_root = sa_midi - 12 if sa_midi >= 57 else sa_midi

    has_major_3 = 4 in raga_pcs
    has_minor_3 = 3 in raga_pcs
    has_komal_r = 1 in raga_pcs
    has_tivra_m = 6 in raga_pcs

    tonic_pool = []
    color_pool = []
    borrowed_pool = []

    for tmpl in _SHAKTI_TEMPLATES:
        chord = _realize_chord(
            tmpl, chord_root, sa_midi, sa_hz, sa_spec,
            scale_names, tradition, raga_pcs, vadi_pc,
        )
        if chord is None:
            continue

        out_n = chord["outside_count"]
        pcs = chord["pcs"]

        if out_n == 0:
            if tmpl["role"] == "tonic":
                tonic_pool.append(chord)
            else:
                color_pool.append(chord)
        elif out_n <= 2:
            # Filter borrowed chords for genuine Shakti musicality:
            # - Must share at least 2 pitch classes with the raga
            shared = len(pcs & raga_pcs)
            if shared < 2:
                continue
            # - Must anchor on Sa (0 in pcs) or be a clean upper triad sharing vadi/Pa
            if 0 not in pcs and not chord["has_vadi"]:
                continue
            # - Avoid clunky b9 tonic chords in bright major/pentatonic ragas without komal Re
            if tmpl["key"] in ("I_b9", "maj7_b9", "marwa_6b9") and not has_komal_r:
                continue
            # - Avoid m(maj7) in major-3rd ragas (sounds out of place vs minor ragas)
            if tmpl["key"] == "m_maj7" and has_major_3 and not has_minor_3:
                continue
            # - Avoid marwa_13s11 in minor/shuddha-Ma ragas unless tivra Ma is present
            if tmpl["key"] == "marwa_13s11" and not has_tivra_m:
                continue
            borrowed_pool.append(chord)

    # Guarantee every pool has useful voicings even for very sparse ragas (e.g. pentatonic / Marwa)
    if not tonic_pool:
        # Fallback: take the lowest-outside-count tonic template
        for tmpl in _SHAKTI_TEMPLATES:
            if tmpl["role"] == "tonic":
                c = _realize_chord(tmpl, chord_root, sa_midi, sa_hz, sa_spec,
                                   scale_names, tradition, raga_pcs, vadi_pc)
                if c is not None and c["outside_count"] <= 1:
                    tonic_pool.append(c)
    if not color_pool:
        color_pool = list(borrowed_pool[:4]) or list(tonic_pool)

    return {
        "tonic": tonic_pool,
        "color": color_pool,
        "borrowed": borrowed_pool,
    }


def pick_shakti_chord(palette, rng, prefer_role="color", target_pc=None,
                      allow_borrowed=True, borrowed_prob=0.38, avoid_key=None):
    """
    Choose a musically fitting Shakti chord from the raga palette.

    Args:
        palette:        dict from build_raga_chord_palette
        rng:            numpy Generator
        prefer_role:    "tonic" | "color" | "borrowed"
        target_pc:      optional pitch class (0..11) to align with melody landing note
        allow_borrowed: whether outside-raga Shakti chords may be selected
        borrowed_prob:  probability of picking a borrowed/fusion chord when prefer_role=="color"
        avoid_key:      chord key to avoid repeating back-to-back
    """
    if prefer_role == "tonic":
        pool = list(palette["tonic"])
    elif prefer_role == "borrowed" and allow_borrowed and palette["borrowed"]:
        pool = list(palette["borrowed"])
    else:
        if allow_borrowed and palette["borrowed"] and rng.random() < borrowed_prob:
            pool = list(palette["borrowed"])
        else:
            pool = list(palette["color"]) or list(palette["tonic"])

    if not pool:
        pool = list(palette["tonic"]) or list(palette["color"]) or list(palette["borrowed"])
    if not pool:
        return None

    filtered = [c for c in pool if c["key"] != avoid_key] or pool

    # Weight candidates: favor chords containing target_pc, vadi, and richer 4-note voicings
    weights = []
    for c in filtered:
        w = 1.0
        if target_pc is not None and (target_pc % 12) in c["pcs"]:
            w *= 2.8
        if c["has_vadi"]:
            w *= 1.4
        if len(c["midis"]) >= 4:
            w *= 1.35
        if c["outside_count"] == 1:
            w *= 1.3  # 1 outside note is the sweet spot for subtle Shakti fusion tension
        weights.append(w)

    total_w = sum(weights)
    probs = [w / total_w for w in weights]
    idx = int(rng.choice(len(filtered), p=probs))
    return filtered[idx]


def make_chord_event(chord, step, steps, step_sec, velocity, accent, section,
                     strum="down"):
    """Create a standardized chord event dict compatible with melody events."""
    top_midi = chord["midis"][-1]
    top_freq = chord["freqs"][-1]
    swar_compact = "·".join(s.rstrip("'.") for s in chord["swars"])
    return {
        "type": "chord",
        "swar": swar_compact,
        "note_name": chord["chord_name"],
        "chord_name": chord["chord_name"],
        "chord_role": chord["chord_role"],
        "outside_raga": bool(chord["outside_raga"]),
        "chord_midis": list(chord["midis"]),
        "chord_freqs": list(chord["freqs"]),
        "chord_notes": list(chord["notes"]),
        "chord_swars": list(chord["swars"]),
        "strum": strum,
        "freq": top_freq,
        "midi": int(top_midi),
        "step": int(step),
        "steps": int(steps),
        "start_sec": step * step_sec,
        "dur_sec": steps * step_sec,
        "velocity": int(velocity),
        "accent": bool(accent),
        "label": chord["chord_name"],
        "section": section,
        "slide_from_hz": None,
    }
