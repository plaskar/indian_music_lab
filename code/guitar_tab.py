"""
guitar_tab.py — Ergonomic 6-String Guitar Tablature for Improvised Raga Pieces
==============================================================================
Converts note events (from `improvised_raga.generate_improvisation` or
`carnatic_improv.generate_carnatic_improvisation`) into standard 6-string guitar
tablature (E A D G B e), using dynamic programming to choose playable string/fret
positions that keep meends (slides) on a single string and minimize hand shifts.

Quick Start:
    import improvised_raga as ir
    import hindustani_talas as ht
    import guitar_tab as gt

    events = ir.generate_improvisation(raga="yaman", cycles=4, seed=42)
    vibhag = ht.HINDUSTANI_TALAS["teental"]["vibhag"]
    print(gt.events_to_tab(events, grouping=vibhag))

CLI Usage:
    python3 code/guitar_tab.py --raga yaman --tala teental --cycles 4 --seed 42
"""

import argparse
import math

import shakti_chords as sc

# Standard tuning from string 1 (high e) down to string 6 (low E)
STANDARD_TUNING = (
    ("e", 64),  # String 1: E4
    ("B", 59),  # String 2: B3
    ("G", 55),  # String 3: G3
    ("D", 50),  # String 4: D3
    ("A", 45),  # String 5: A2
    ("E", 40),  # String 6: E2
)

MAX_FRET = 19
STEPS_PER_BEAT = 4


def candidate_positions(midi_note, tuning=STANDARD_TUNING, max_fret=MAX_FRET):
    """Return all playable (string_idx, fret) pairs for a MIDI note (0 = high e .. 5 = low E)."""
    positions = []
    for s_idx, (_, open_midi) in enumerate(tuning):
        fret = midi_note - open_midi
        if 0 <= fret <= max_fret:
            positions.append((s_idx, fret))
    if not positions:
        # Clamp to nearest playable string if an extreme note occurs
        s_idx, (_, open_midi) = min(
            enumerate(tuning),
            key=lambda item: min(abs(midi_note - item[1][1]), abs(midi_note - (item[1][1] + max_fret))),
        )
        fret = max(0, min(max_fret, midi_note - open_midi))
        positions.append((s_idx, fret))
    return positions


def assign_fingerings(events, tuning=STANDARD_TUNING, max_fret=MAX_FRET):
    """
    Choose an ergonomic (string, fret) fingering for every event via dynamic programming.

    Returns:
        list of dicts with keys:
          - index:       original index in `events`
          - string_idx:  0 (high e) .. 5 (low E)
          - string_num:  1 (high e) .. 6 (low E)
          - string_name: 'e', 'B', 'G', 'D', 'A', 'E'
          - fret:        integer fret number (0..max_fret)
          - slide:       '/' (slide up), '\\' (slide down), or ''
    """
    if not events:
        return []

    cands = [candidate_positions(int(ev["midi"]), tuning, max_fret) for ev in events]
    n = len(events)

    # Viterbi DP tables: dp[i][j] = min cost ending at candidate j of event i
    dp = []
    parent = []

    # First note cost: prefer comfortable lower-mid neck (frets 0..7)
    first_costs = []
    for s_idx, fret in cands[0]:
        cost = 0.25 * fret + (0.0 if fret <= 7 else 0.4 * (fret - 7))
        # Slight preference for middle strings (D, G, B) on the opening note
        cost += 0.15 * abs(s_idx - 2.5)
        first_costs.append(cost)
    dp.append(first_costs)
    parent.append([-1] * len(cands[0]))

    for i in range(1, n):
        ev = events[i]
        prev_ev = events[i - 1]
        is_slide = bool(ev.get("slide_from_hz"))
        same_section = ev.get("section") == prev_ev.get("section")
        gap_steps = int(ev.get("step", 0)) - (int(prev_ev.get("step", 0)) + int(prev_ev.get("steps", 1)))
        breath = gap_steps >= 2 or not same_section

        cur_costs = []
        cur_parents = []
        for s_idx, fret in cands[i]:
            # Intrinsic comfort of this fret (lower neck is easier, open string is handy)
            base_cost = 0.18 * fret + (0.0 if fret <= 9 else 0.35 * (fret - 9))
            if is_slide and fret == 0:
                base_cost += 2.5  # hard to slide into an open string

            best_cost = float("inf")
            best_p = 0
            for p_idx, (ps_idx, pfret) in enumerate(cands[i - 1]):
                trans = 0.0
                string_jump = abs(s_idx - ps_idx)

                if is_slide:
                    # A meend/slide should happen along the same string
                    if s_idx == ps_idx:
                        fret_diff = abs(fret - pfret)
                        trans += 0.15 * fret_diff
                        if pfret == 0:
                            trans += 1.5
                    else:
                        trans += 14.0 + 1.5 * string_jump
                else:
                    # Normal plucked transition: minimize hand position shift & string skips
                    if fret == 0 or pfret == 0:
                        # Open string lets the fretting hand reposition freely
                        fret_shift = 0.25 * abs(fret - pfret)
                    else:
                        fret_shift = abs(fret - pfret)
                    if breath:
                        fret_shift *= 0.45
                    # Small hand span (<= 3 frets) is very comfortable; > 4 frets requires a shift
                    trans += 0.65 * fret_shift + 1.1 * max(0, fret_shift - 3.5)
                    trans += 0.55 * string_jump + 0.5 * max(0, string_jump - 1)
                    # Repeated identical note: keep same string & fret
                    if int(ev["midi"]) == int(prev_ev["midi"]) and s_idx != ps_idx:
                        trans += 3.0

                total = dp[i - 1][p_idx] + base_cost + trans
                if total < best_cost:
                    best_cost = total
                    best_p = p_idx

            cur_costs.append(best_cost)
            cur_parents.append(best_p)
        dp.append(cur_costs)
        parent.append(cur_parents)

    # Backtrack optimal path
    best_last = min(range(len(dp[-1])), key=lambda j: dp[-1][j])
    chosen = [None] * n
    idx = best_last
    for i in range(n - 1, -1, -1):
        chosen[i] = cands[i][idx]
        idx = parent[i][idx]

    result = []
    for i, (s_idx, fret) in enumerate(chosen):
        ev = events[i]
        chord_midis = ev.get("chord_midis")
        if chord_midis:
            # Anchor hand position near the preceding/following melodic fret when available
            anchor = 3
            if i > 0 and not events[i - 1].get("chord_midis"):
                anchor = chosen[i - 1][1]
            elif i + 1 < n and not events[i + 1].get("chord_midis"):
                anchor = chosen[i + 1][1]
            voicing = (
                sc.find_chord_voicing(chord_midis, tuning=tuning, max_fret=min(15, max_fret),
                                      max_span=4, anchor_fret=anchor)
                or sc.find_chord_voicing(chord_midis, tuning=tuning, max_fret=max_fret,
                                         max_span=5, anchor_fret=anchor)
            )
            if voicing:
                chord_notes = [
                    {
                        "string_idx": cs,
                        "string_num": cs + 1,
                        "string_name": tuning[cs][0],
                        "fret": int(cf),
                    }
                    for cs, cf in voicing
                ]
                root_s, root_f = voicing[0]
                result.append({
                    "index": i,
                    "is_chord": True,
                    "chord_name": ev.get("chord_name", ""),
                    "chord_notes": chord_notes,
                    "string_idx": root_s,
                    "string_num": root_s + 1,
                    "string_name": tuning[root_s][0],
                    "fret": int(root_f),
                    "slide": "",
                })
                continue

        slide = ""
        if i > 0 and ev.get("slide_from_hz"):
            prev_midi = int(events[i - 1]["midi"])
            cur_midi = int(ev["midi"])
            if cur_midi > prev_midi:
                slide = "/"
            elif cur_midi < prev_midi:
                slide = "\\"
        result.append({
            "index": i,
            "is_chord": False,
            "chord_name": None,
            "chord_notes": None,
            "string_idx": s_idx,
            "string_num": s_idx + 1,
            "string_name": tuning[s_idx][0],
            "fret": int(fret),
            "slide": slide,
        })
    return result


def _pad_token(token, width, fill="-"):
    """Right-pad a tablature token to a fixed column width using `fill`."""
    if len(token) >= width:
        return token[:width]
    return token + fill * (width - len(token))


def events_to_tab_data(events, grouping, steps_per_beat=STEPS_PER_BEAT,
                       tuning=STANDARD_TUNING, max_fret=MAX_FRET, col_width=3):
    """
    Build structured cycle-by-cycle guitar tablature data plus formatted ASCII text.

    Returns dict:
        tuning_label: "E A D G B e (Standard)"
        fingerings:   list of fingering dicts (aligned with `events`)
        cycles:       list of cycle dicts with header, swar_line, and 6 string rows
                      (each row containing token cells so the UI can highlight live notes)
        text:         complete plain-text ASCII guitar tablature
    """
    fingerings = assign_fingerings(events, tuning=tuning, max_fret=max_fret)
    tuning_label = " ".join(name for name, _ in reversed(tuning)) + " (Standard)"
    if not events:
        return {"tuning_label": tuning_label, "fingerings": [], "cycles": [], "text": ""}

    beats_per_cycle = sum(grouping)
    cycle_steps = beats_per_cycle * steps_per_beat
    last_step = max(int(ev["step"]) + int(ev["steps"]) for ev in events)
    total_cycles = math.ceil(last_step / cycle_steps)

    # Map starting step -> (event_index, event, fingering)
    by_step = {}
    section_by_cycle = {}
    for i, (ev, fg) in enumerate(zip(events, fingerings)):
        st = int(ev["step"])
        by_step[st] = (i, ev, fg)
        c_idx = st // cycle_steps
        section_by_cycle.setdefault(c_idx, ev.get("section", ""))

    # Keep the first non-empty section label per cycle, preferring more descriptive sections
    for ev in reversed(events):
        section_by_cycle[int(ev["step"]) // cycle_steps] = ev.get("section", "")

    cycles_out = []
    text_blocks = [
        f"Tuning: {tuning_label}   |   Legend: / slide up, \\ slide down (meend), > accent",
        "",
    ]

    for c in range(total_cycles):
        c_start = c * cycle_steps
        c_end = c_start + cycle_steps
        # Skip trailing completely empty cycles
        if not any(c_start <= s < c_end for s in by_step):
            continue

        sec = section_by_cycle.get(c, "")
        header = f"Cycle {c + 1}" + (f"  [{sec}]" if sec else "")

        swar_cells = []
        string_rows = [[] for _ in range(len(tuning))]

        cursor = c_start
        for v_idx, v_beats in enumerate(grouping):
            if v_idx > 0:
                swar_cells.append({"text": "|", "idx": None})
                for s_idx in range(len(tuning)):
                    string_rows[s_idx].append({"text": "|", "idx": None})

            v_steps = v_beats * steps_per_beat
            for offset in range(v_steps):
                step = cursor + offset
                # Subtle beat separator space between beats inside a vibhag
                if offset > 0 and offset % steps_per_beat == 0:
                    swar_cells.append({"text": " ", "idx": None})
                    for s_idx in range(len(tuning)):
                        string_rows[s_idx].append({"text": "-", "idx": None})

                entry = by_step.get(step)
                if entry is None:
                    swar_cells.append({"text": " " * col_width, "idx": None})
                    for s_idx in range(len(tuning)):
                        string_rows[s_idx].append({"text": "-" * col_width, "idx": None})
                else:
                    ev_idx, ev, fg = entry
                    if fg.get("is_chord") and fg.get("chord_notes"):
                        chord_lbl = (">" if ev.get("accent") else "") + (ev.get("chord_name") or ev.get("swar", ""))
                        swar_cells.append({
                            "text": _pad_token(chord_lbl, col_width, fill=" "),
                            "full_label": chord_lbl,
                            "is_chord": True,
                            "idx": ev_idx,
                            "accent": bool(ev.get("accent")),
                        })
                        by_str = {cn["string_idx"]: cn["fret"] for cn in fg["chord_notes"]}
                        for s_idx in range(len(tuning)):
                            if s_idx in by_str:
                                string_rows[s_idx].append({
                                    "text": _pad_token(str(by_str[s_idx]), col_width, fill="-"),
                                    "idx": ev_idx,
                                    "accent": bool(ev.get("accent")),
                                    "is_chord": True,
                                })
                            else:
                                string_rows[s_idx].append({"text": "-" * col_width, "idx": None})
                    else:
                        swar_tok = (">" if ev.get("accent") else "") + ev.get("swar", "")
                        swar_cells.append({
                            "text": _pad_token(swar_tok, col_width, fill=" "),
                            "full_label": swar_tok,
                            "is_chord": False,
                            "idx": ev_idx,
                            "accent": bool(ev.get("accent")),
                        })
                        fret_tok = f"{fg['slide']}{fg['fret']}"
                        for s_idx in range(len(tuning)):
                            if s_idx == fg["string_idx"]:
                                string_rows[s_idx].append({
                                    "text": _pad_token(fret_tok, col_width, fill="-"),
                                    "idx": ev_idx,
                                    "accent": bool(ev.get("accent")),
                                })
                            else:
                                string_rows[s_idx].append({"text": "-" * col_width, "idx": None})
            cursor += v_steps

        # Assemble plain text lines for this cycle (allowing full chord names to flow into empty space)
        cell_starts = []
        pos = 0
        for cell in swar_cells:
            cell_starts.append(pos)
            pos += len(cell["text"])
        canvas = list(" " * (pos + 12))
        for ci_idx, cell in enumerate(swar_cells):
            start_col = cell_starts[ci_idx]
            if cell.get("full_label"):
                lbl = cell["full_label"]
                # Find max space before next occupied cell or barline
                next_col = len(canvas)
                for nxt in range(ci_idx + 1, len(swar_cells)):
                    nc = swar_cells[nxt]
                    if nc.get("idx") is not None or nc["text"].strip() == "|":
                        next_col = max(start_col + len(cell["text"]), cell_starts[nxt] - 1)
                        break
                avail = max(len(cell["text"]), next_col - start_col)
                clipped = lbl[:avail]
                for k, ch in enumerate(clipped):
                    canvas[start_col + k] = ch
            elif cell["text"] == "|":
                canvas[start_col] = "|"
        swar_line = "   " + "".join(canvas).rstrip()
        ascii_rows = []
        structured_rows = []
        for s_idx, (s_name, _) in enumerate(tuning):
            prefix = f"{s_name}|-"
            body = "".join(cell["text"] for cell in string_rows[s_idx])
            ascii_rows.append(prefix + body + "|")
            structured_rows.append({
                "string_name": s_name,
                "cells": string_rows[s_idx],
            })

        cycles_out.append({
            "cycle": c + 1,
            "section": sec,
            "header": header,
            "swar_cells": swar_cells,
            "rows": structured_rows,
        })

        text_blocks.append(header)
        text_blocks.append(swar_line)
        text_blocks.extend(ascii_rows)
        text_blocks.append("")

    return {
        "tuning_label": tuning_label,
        "fingerings": fingerings,
        "cycles": cycles_out,
        "text": "\n".join(text_blocks).rstrip() + "\n",
    }


def events_to_tab(events, grouping, steps_per_beat=STEPS_PER_BEAT,
                  tuning=STANDARD_TUNING, max_fret=MAX_FRET, col_width=3):
    """Return plain-text 6-string ASCII guitar tablature for a sequence of note events."""
    return events_to_tab_data(
        events, grouping, steps_per_beat=steps_per_beat,
        tuning=tuning, max_fret=max_fret, col_width=col_width,
    )["text"]


if __name__ == "__main__":
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import hindustani_talas as ht
    import improvised_raga as ir

    parser = argparse.ArgumentParser(description="Print 6-string guitar tablature for an improvised raga piece")
    parser.add_argument("--raga", default="yaman", help="Hindustani raga key (default: yaman)")
    parser.add_argument("--tala", default="teental", help="Hindustani tala key (default: teental)")
    parser.add_argument("--cycles", type=int, default=4, help="Improvised tala cycles (default: 4)")
    parser.add_argument("--bpm", type=float, default=90, help="Matras per minute (default: 90)")
    parser.add_argument("--sa", default=ir.DEFAULT_SA, help=f"Root note (default: {ir.DEFAULT_SA})")
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    parser.add_argument("--density", type=float, default=0.5, help="Note density 0..1")
    parser.add_argument("--adventure", type=float, default=0.5, help="Adventure 0..1")
    args = parser.parse_args()

    evs = ir.generate_improvisation(
        raga=args.raga, cycles=args.cycles, bpm=args.bpm, sa=args.sa,
        tala=args.tala, seed=args.seed, density=args.density, adventure=args.adventure,
    )
    vibhag = ht.HINDUSTANI_TALAS[args.tala.lower()]["vibhag"]
    print(events_to_tab(evs, grouping=vibhag))
