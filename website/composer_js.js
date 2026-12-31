/*
 * website/composer_js.js — Complete Client-Side JavaScript Raga & Tala Improviser
 * ================================================================================
 * Faithful browser port of:
 *   - code/shakti_chords.py   (Western spelling, 30 Shakti voicings, 6-string chord solver)
 *   - code/improvised_raga.py (Hindustani melodic + Shakti chord improviser)
 *   - code/carnatic_improv.py (Carnatic raga/tala improviser)
 *   - code/guitar_tab.py      (Viterbi DP + chord 6-string ASCII tablature)
 *   - code/audio_to_musescore.py (Polyphonic MusicXML 4.0 + Standard MIDI .mid writers)
 *
 * Works completely client-side (zero server compute) and supports long pieces (up to 100 cycles).
 * Also compatible with Node.js for automated testing.
 */
(function (root) {
  "use strict";

  const STEPS = 4; // 16th-note grid (DIVISIONS = 4)
  const LOWEST = -5;
  const HIGHEST = 16;
  const GUITAR_LOW = 40;
  const GUITAR_HIGH = 83;
  const MAX_FRET = 19;

  const STANDARD_TUNING = [
    ["e", 64], // String 1: E4
    ["B", 59], // String 2: B3
    ["G", 55], // String 3: G3
    ["D", 50], // String 4: D3
    ["A", 45], // String 5: A2
    ["E", 40], // String 6: E2
  ];

  // ============================================================================
  // 1. SEEDED PRNG (Mulberry32 + Box-Muller Gaussian)
  // ============================================================================
  function createRng(seed) {
    let a = (Number(seed) >>> 0) || 1;
    function random() {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    function integers(low, high) {
      return low + Math.floor(random() * (high - low));
    }
    function normal(mean = 0, std = 1) {
      let u1 = 0, u2 = 0;
      while (u1 <= 1e-12) u1 = random();
      u2 = random();
      const z = Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
      return mean + std * z;
    }
    function choice(arr, probs) {
      if (!probs) return arr[Math.floor(random() * arr.length)];
      let r = random();
      let acc = 0;
      for (let i = 0; i < arr.length; i++) {
        acc += probs[i];
        if (r <= acc || i === arr.length - 1) return arr[i];
      }
      return arr[arr.length - 1];
    }
    function permutation(arr) {
      const out = arr.slice();
      for (let i = out.length - 1; i > 0; i--) {
        const j = Math.floor(random() * (i + 1));
        [out[i], out[j]] = [out[j], out[i]];
      }
      return out;
    }
    return { random, integers, normal, choice, permutation };
  }

  // ============================================================================
  // 2. PITCH TABLES, SHRUTI RATIOS & WESTERN SPELLING
  // ============================================================================
  const NOTE_SEMITONES = {
    C: 0, "C#": 1, DB: 1, D: 2, "D#": 3, EB: 3,
    E: 4, F: 5, "F#": 6, GB: 6, G: 7, "G#": 8,
    AB: 8, A: 9, "A#": 10, BB: 10, B: 11,
  };

  const HINDUSTANI_SEMITONES = {
    S: 0, r_low: 1, r: 1, R: 2, g_low: 3, g: 3, G: 4,
    m: 5, M: 6, M_high: 6, P: 7, d_low: 8, d: 8, D: 9,
    n_low: 10, n: 10, N: 11,
  };

  const HINDUSTANI_RATIOS = {
    S: 1.0, r_low: 256 / 243, r: 16 / 15, R: 9 / 8, g_low: 32 / 27,
    g: 6 / 5, G: 5 / 4, m: 4 / 3, M: 45 / 32, M_high: 729 / 512,
    P: 3 / 2, d_low: 128 / 81, d: 8 / 5, D: 27 / 16,
    n: 9 / 5, n_low: 16 / 9, N: 15 / 8,
  };

  const CARNATIC_SEMITONES = {
    S: 0, R1: 1, R2: 2, G1: 2, R3: 3, G2: 3, G3: 4,
    M1: 5, M2: 6, P: 7, D1: 8, D2: 9, N1: 9, D3: 10, N2: 10, N3: 11,
  };

  const CARNATIC_RATIOS = {
    S: 1.0, R1: 16 / 15, R2: 9 / 8, G1: 9 / 8, R3: 6 / 5, G2: 6 / 5,
    G3: 5 / 4, M1: 4 / 3, M2: 45 / 32, P: 3 / 2, D1: 8 / 5,
    D2: 27 / 16, N1: 27 / 16, D3: 9 / 5, N2: 9 / 5, N3: 15 / 8,
  };

  const LETTERS = ["C", "D", "E", "F", "G", "A", "B"];
  const LETTER_PC = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
  const SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  const FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
  const REL_TO_DEGREE = [0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6];
  const FLAT_DEGREES = new Set([1, 3, 8, 10]);
  const AWKWARD = new Set(["E:1", "B:1", "F:-1", "C:-1"]);
  const HIND_CHROM = ["S", "r", "R", "g", "G", "m", "M", "P", "d", "D", "n", "N"];
  const CARN_CHROM = ["S", "R1", "R2", "G2", "G3", "M1", "M2", "P", "D1", "D2", "N2", "N3"];

  function mod12(x) {
    return ((x % 12) + 12) % 12;
  }

  function parseRootHz(sa = "D3") {
    if (typeof sa === "number" && isFinite(sa) && sa > 0) return sa;
    const s = String(sa).trim().toUpperCase();
    const m = /^([A-G][#B]?)(-?\d)?$/.exec(s);
    if (!m) throw new Error(`Unrecognized root note '${sa}'`);
    const pc = NOTE_SEMITONES[m[1]];
    const oct = m[2] !== undefined ? parseInt(m[2], 10) : 4;
    const midi = (oct + 1) * 12 + pc;
    return 440.0 * Math.pow(2.0, (midi - 69) / 12.0);
  }

  function parseSaLetter(saSpec, saMidi) {
    if (typeof saSpec === "string") {
      const m = /^\s*([A-Ga-g])/.exec(saSpec);
      if (m) return LETTERS.indexOf(m[1].toUpperCase());
    }
    return LETTERS.indexOf(SHARP_NAMES[mod12(saMidi)][0]);
  }

  function pitchClassName(midiNote, saMidi = 50, saSpec = null) {
    const pc = mod12(midiNote);
    const rel = mod12(midiNote - saMidi);
    const saLetterIdx = parseSaLetter(saSpec, saMidi);
    const deg = REL_TO_DEGREE[rel];
    const targetLetter = LETTERS[(saLetterIdx + deg) % 7];
    const natPc = LETTER_PC[targetLetter];
    const alter = mod12(pc - natPc + 6) - 6;

    if ((alter === -1 || alter === 0 || alter === 1) && !AWKWARD.has(`${targetLetter}:${alter}`)) {
      const acc = alter === 1 ? "#" : alter === -1 ? "b" : "";
      return targetLetter + acc;
    }
    return FLAT_DEGREES.has(rel) ? FLAT_NAMES[pc] : SHARP_NAMES[pc];
  }

  function midiToWesternNote(midiNote, saMidi = 50, saSpec = null, includeOctave = true) {
    const name = pitchClassName(midiNote, saMidi, saSpec);
    if (!includeOctave) return name;
    const octave = Math.floor(midiNote / 12) - 1;
    return `${name}${octave}`;
  }

  function chromaticSwarName(semitoneFromSa, scaleNames, tradition = "hindustani") {
    const pc = mod12(semitoneFromSa);
    const octIdx = Math.floor(semitoneFromSa / 12);
    let base = scaleNames && scaleNames[pc];
    if (!base) {
      const tbl = tradition === "carnatic" ? CARN_CHROM : HIND_CHROM;
      base = tbl[pc];
    }
    const suffix = octIdx < 0 ? "." : octIdx > 0 ? "'" : "";
    return base + suffix;
  }

  function swarToSemitone(swar, tradition) {
    const last = swar[swar.length - 1];
    const oct = last === "'" ? 12 : last === "." ? -12 : 0;
    const base = swar.replace(/['.]+$/, "");
    const tbl = tradition === "carnatic" ? CARNATIC_SEMITONES : HINDUSTANI_SEMITONES;
    return tbl[base] + oct;
  }

  function swarToHz(swar, saHz, tradition, overrides) {
    let s = swar.trim();
    let mult = 1.0;
    if (s.endsWith("'")) { mult = 2.0; s = s.slice(0, -1); }
    else if (s.endsWith(".")) { mult = 0.5; s = s.slice(0, -1); }
    if (overrides && overrides[s]) s = overrides[s];
    const ratios = tradition === "carnatic" ? CARNATIC_RATIOS : HINDUSTANI_RATIOS;
    if (ratios[s] !== undefined) return saHz * ratios[s] * mult;
    const semi = swarToSemitone(swar, tradition);
    return saHz * Math.pow(2.0, semi / 12.0);
  }

  // ============================================================================
  // 3. SHAKTI CHORDS & ERGONOMIC 6-STRING CHORD VOICING SOLVER
  // ============================================================================
  function findChordVoicing(midis, tuning = STANDARD_TUNING, maxFret = 15, maxSpan = 4, anchorFret = 3) {
    const sorted = midis.map((m) => Math.round(m)).sort((a, b) => a - b);
    const n = sorted.length;
    if (n === 0 || n > tuning.length) return null;

    const perNote = [];
    for (const m of sorted) {
      const opts = [];
      for (let sIdx = 0; sIdx < tuning.length; sIdx++) {
        const fret = m - tuning[sIdx][1];
        if (fret >= 0 && fret <= maxFret) opts.push([sIdx, fret]);
      }
      if (!opts.length) return null;
      perNote.push(opts);
    }

    let best = null;
    let bestCost = Infinity;
    const chosen = [];

    function backtrack(idx, prevSIdx) {
      if (idx === n) {
        const fretted = [];
        let openCount = 0;
        for (const [, f] of chosen) {
          if (f > 0) fretted.push(f);
          else openCount++;
        }
        const span = fretted.length ? Math.max(...fretted) - Math.min(...fretted) : 0;
        if (span > maxSpan) return;
        const avgFret = fretted.length ? fretted.reduce((a, b) => a + b, 0) / fretted.length : 0;
        let gaps = 0;
        for (let k = 0; k < n - 1; k++) {
          gaps += Math.max(0, chosen[k][0] - chosen[k + 1][0] - 1);
        }
        let cost = 0.30 * avgFret + 0.70 * span + 0.25 * Math.abs(avgFret - anchorFret)
          + 0.45 * gaps - 0.65 * openCount;
        if (avgFret > 9) cost += 0.6 * (avgFret - 9);
        if (cost < bestCost) {
          bestCost = cost;
          best = chosen.map(([s, f]) => [s, f]);
        }
        return;
      }
      for (const [sIdx, fret] of perNote[idx]) {
        if (prevSIdx !== null && sIdx >= prevSIdx) continue;
        chosen.push([sIdx, fret]);
        let minF = Infinity, maxF = -Infinity, anyF = false;
        for (const [, f] of chosen) {
          if (f > 0) { anyF = true; if (f < minF) minF = f; if (f > maxF) maxF = f; }
        }
        if (!anyF || maxF - minF <= maxSpan) {
          backtrack(idx + 1, sIdx);
        }
        chosen.pop();
      }
    }

    backtrack(0, null);
    return best;
  }

  const SHAKTI_TEMPLATES = [
    { key: "maj7_s11", intervals: [0, 6, 11, 16], role: "tonic", fmt: ["root", "maj7#11"] },
    { key: "II_over_I", intervals: [0, 6, 9, 14], role: "color", fmt: ["slash", 2, ""] },
    { key: "maj7", intervals: [0, 7, 11, 16], role: "tonic", fmt: ["root", "maj7"] },
    { key: "add9", intervals: [0, 4, 7, 14], role: "tonic", fmt: ["root", "add9"] },
    { key: "6_9", intervals: [0, 4, 9, 14], role: "tonic", fmt: ["root", "6/9"] },
    { key: "V_over_I", intervals: [0, 7, 11, 14], role: "color", fmt: ["slash", 7, ""] },
    { key: "IV6_over_I", intervals: [0, 5, 9, 14], role: "color", fmt: ["slash", 5, "6"] },
    { key: "iii7", intervals: [4, 7, 11, 14], role: "color", fmt: ["offset", 4, "m7"] },
    { key: "vi7", intervals: [9, 12, 16, 19], role: "color", fmt: ["offset", 9, "m7"] },
    { key: "dom9", intervals: [0, 4, 10, 14], role: "color", fmt: ["root", "9"] },
    { key: "sus2", intervals: [0, 7, 12, 14], role: "tonic", fmt: ["root", "sus2"] },
    { key: "sus4", intervals: [0, 5, 7, 12], role: "color", fmt: ["root", "sus4"] },
    { key: "bVII_over_I", intervals: [0, 5, 10, 14], role: "color", fmt: ["slash", 10, ""] },
    { key: "vm7_over_I", intervals: [0, 7, 10, 14], role: "color", fmt: ["root", "9sus4"] },
    { key: "m7", intervals: [0, 7, 10, 15], role: "tonic", fmt: ["root", "m7"] },
    { key: "m9", intervals: [0, 3, 10, 14], role: "tonic", fmt: ["root", "m9"] },
    { key: "m11", intervals: [0, 5, 10, 15], role: "tonic", fmt: ["root", "m11"] },
    { key: "m_add9", intervals: [0, 3, 7, 14], role: "tonic", fmt: ["root", "m(add9)"] },
    { key: "IV_over_I", intervals: [0, 5, 9, 12], role: "color", fmt: ["slash", 5, ""] },
    { key: "bVI_over_I", intervals: [0, 8, 12, 15], role: "color", fmt: ["slash", 8, ""] },
    { key: "iv7_over_I", intervals: [0, 5, 8, 15], role: "color", fmt: ["slash", 5, "m7"] },
    { key: "m_maj7", intervals: [0, 3, 7, 11], role: "borrowed", fmt: ["root", "m(maj7)"] },
    { key: "bII_over_I", intervals: [0, 5, 8, 13], role: "color", fmt: ["slash", 1, ""] },
    { key: "bIImaj7", intervals: [1, 5, 8, 12], role: "color", fmt: ["offset", 1, "maj7"] },
    { key: "I_b9", intervals: [0, 4, 7, 13], role: "tonic", fmt: ["root", "(b9)"] },
    { key: "maj7_b9", intervals: [0, 4, 11, 13], role: "tonic", fmt: ["root", "maj7(b9)"] },
    { key: "iv_over_I", intervals: [0, 5, 8, 12], role: "color", fmt: ["slash", 5, "m"] },
    { key: "marwa_13s11", intervals: [0, 6, 9, 16], role: "tonic", fmt: ["root", "13#11"] },
    { key: "marwa_6b9", intervals: [0, 4, 9, 13], role: "color", fmt: ["root", "6(b9)"] },
    { key: "open5", intervals: [0, 7, 12], role: "tonic", fmt: ["root", "5"] },
  ];

  function formatChordSymbol(fmt, chordRootMidi, saMidi, saSpec) {
    const rootName = pitchClassName(chordRootMidi, saMidi, saSpec);
    if (fmt[0] === "root") return `${rootName}${fmt[1]}`;
    if (fmt[0] === "slash") {
      const upper = pitchClassName(chordRootMidi + fmt[1], saMidi, saSpec);
      return `${upper}${fmt[2]}/${rootName}`;
    }
    if (fmt[0] === "offset") {
      const name = pitchClassName(chordRootMidi + fmt[1], saMidi, saSpec);
      return `${name}${fmt[2]}`;
    }
    return rootName;
  }

  function realizeChord(tmpl, chordRootMidi, saMidi, saHz, saSpec, scaleNames, tradition, ragaPcs, vadiPc) {
    let midis = tmpl.intervals.map((iv) => chordRootMidi + iv);
    let fingering = findChordVoicing(midis);
    if (!fingering) {
      for (const shift of [12, -12]) {
        const shifted = midis.map((m) => m + shift);
        if (Math.min(...shifted) >= 40 && Math.max(...shifted) <= 79) {
          const fg = findChordVoicing(shifted);
          if (fg) { midis = shifted; fingering = fg; break; }
        }
      }
    }
    if (!fingering) return null;

    const pcs = new Set(tmpl.intervals.map((iv) => mod12(iv)));
    let outsideCount = 0;
    let sharedCount = 0;
    for (const pc of pcs) {
      if (ragaPcs.has(pc)) sharedCount++;
      else outsideCount++;
    }
    const outsideRaga = outsideCount > 0;
    const freqs = midis.map((m) => saHz * Math.pow(2.0, (m - saMidi) / 12.0));
    const notes = midis.map((m) => midiToWesternNote(m, saMidi, saSpec));
    const swars = midis.map((m) => chromaticSwarName(m - saMidi, scaleNames, tradition));
    const chordName = formatChordSymbol(tmpl.fmt, chordRootMidi, saMidi, saSpec);

    return {
      key: tmpl.key,
      chord_name: chordName,
      chord_role: outsideRaga ? "borrowed" : tmpl.role,
      outside_raga: outsideRaga,
      outside_count: outsideCount,
      shared_count: sharedCount,
      has_vadi: pcs.has(mod12(vadiPc)),
      pcs,
      midis,
      freqs,
      notes,
      swars,
      fingering,
    };
  }

  function buildRagaChordPalette(ragaPcs, vadiPc, saMidi, saHz, saSpec, scaleNames, tradition) {
    const chordRoot = saMidi >= 57 ? saMidi - 12 : saMidi;
    const hasMajor3 = ragaPcs.has(4);
    const hasMinor3 = ragaPcs.has(3);
    const hasKomalR = ragaPcs.has(1);
    const hasTivraM = ragaPcs.has(6);

    const tonic = [], color = [], borrowed = [];
    for (const tmpl of SHAKTI_TEMPLATES) {
      const ch = realizeChord(tmpl, chordRoot, saMidi, saHz, saSpec, scaleNames, tradition, ragaPcs, vadiPc);
      if (!ch) continue;
      if (ch.outside_count === 0) {
        if (tmpl.role === "tonic") tonic.push(ch);
        else color.push(ch);
      } else if (ch.outside_count <= 2) {
        if (ch.shared_count < 2) continue;
        if (!ch.pcs.has(0) && !ch.has_vadi) continue;
        if ((tmpl.key === "I_b9" || tmpl.key === "maj7_b9" || tmpl.key === "marwa_6b9") && !hasKomalR) continue;
        if (tmpl.key === "m_maj7" && hasMajor3 && !hasMinor3) continue;
        if (tmpl.key === "marwa_13s11" && !hasTivraM) continue;
        borrowed.push(ch);
      }
    }

    if (!tonic.length) {
      for (const tmpl of SHAKTI_TEMPLATES) {
        if (tmpl.role === "tonic") {
          const ch = realizeChord(tmpl, chordRoot, saMidi, saHz, saSpec, scaleNames, tradition, ragaPcs, vadiPc);
          if (ch && ch.outside_count <= 1) tonic.push(ch);
        }
      }
    }
    const finalColor = color.length ? color : (borrowed.length ? borrowed.slice(0, 4) : tonic.slice());
    return { tonic, color: finalColor, borrowed };
  }

  function pickShaktiChord(palette, rng, opts = {}) {
    const {
      preferRole = "color",
      targetPc = null,
      allowBorrowed = true,
      borrowedProb = 0.38,
      avoidKey = null,
    } = opts;
    let pool;
    if (preferRole === "tonic") {
      pool = palette.tonic.slice();
    } else if (preferRole === "borrowed" && allowBorrowed && palette.borrowed.length) {
      pool = palette.borrowed.slice();
    } else if (allowBorrowed && palette.borrowed.length && rng.random() < borrowedProb) {
      pool = palette.borrowed.slice();
    } else {
      pool = palette.color.length ? palette.color.slice() : palette.tonic.slice();
    }
    if (!pool.length) pool = palette.tonic.length ? palette.tonic : (palette.color.length ? palette.color : palette.borrowed);
    if (!pool.length) return null;

    const filtered = pool.filter((c) => c.key !== avoidKey);
    const list = filtered.length ? filtered : pool;

    const weights = list.map((c) => {
      let w = 1.0;
      if (targetPc !== null && c.pcs.has(mod12(targetPc))) w *= 2.8;
      if (c.has_vadi) w *= 1.4;
      if (c.midis.length >= 4) w *= 1.35;
      if (c.outside_count === 1) w *= 1.3;
      return w;
    });
    const sumW = weights.reduce((a, b) => a + b, 0);
    return rng.choice(list, weights.map((w) => w / sumW));
  }

  function makeChordEvent(chord, step, steps, stepSec, velocity, accent, section, strum = "down") {
    const topMidi = chord.midis[chord.midis.length - 1];
    const topFreq = chord.freqs[chord.freqs.length - 1];
    const swarCompact = chord.swars.map((s) => s.replace(/['.]+$/, "")).join("·");
    return {
      type: "chord",
      swar: swarCompact,
      note_name: chord.chord_name,
      chord_name: chord.chord_name,
      chord_role: chord.chord_role,
      outside_raga: Boolean(chord.outside_raga),
      chord_midis: chord.midis.slice(),
      chord_freqs: chord.freqs.slice(),
      chord_notes: chord.notes.slice(),
      chord_swars: chord.swars.slice(),
      strum,
      freq: topFreq,
      midi: topMidi,
      step: Math.round(step),
      steps: Math.max(1, Math.round(steps)),
      start_sec: step * stepSec,
      dur_sec: Math.max(1, Math.round(steps)) * stepSec,
      velocity: Math.round(velocity),
      accent: Boolean(accent),
      label: chord.chord_name,
      section,
      slide_from_hz: null,
    };
  }

  // ============================================================================
  // 4. RAGA SCALE, RHYTHM CELLS & MELODIC PHRASE ENGINE
  // ============================================================================
  function buildScale(ragaInfo, tradition) {
    const aro = ragaInfo.arohana || [];
    const ava = ragaInfo.avarohana || [];
    function ladder(swars) {
      const base = new Set(swars.map((s) => swarToSemitone(s, tradition)));
      const minB = Math.min(...base);
      const maxB = Math.max(...base);
      const full = new Set(base);
      for (const p of base) {
        if (p - 12 < minB) full.add(p - 12);
        if (p + 12 > maxB) full.add(p + 12);
      }
      return Array.from(full).sort((a, b) => a - b);
    }

    const names = {};
    for (const s of aro.concat(ava)) {
      names[mod12(swarToSemitone(s, tradition))] = s.replace(/['.]+$/, "");
    }

    const restNotes = { 0: 1.0 };
    let vadi = 7;
    if (tradition === "hindustani") {
      const vadiPc = HINDUSTANI_SEMITONES[ragaInfo.vadi] ?? 4;
      const samvadiPc = HINDUSTANI_SEMITONES[ragaInfo.samvadi] ?? 11;
      restNotes[samvadiPc] = 1.5;
      restNotes[vadiPc] = 2.0;
      vadi = vadiPc;
    } else {
      const jeeva = ragaInfo.jeeva_swaras || [];
      const vSw = jeeva[0] || "P";
      const sSw = jeeva[1] || "S";
      restNotes[CARNATIC_SEMITONES[sSw] ?? 0] = 1.5;
      restNotes[CARNATIC_SEMITONES[vSw] ?? 7] = 2.0;
      for (let i = 2; i < jeeva.length; i++) {
        const pc = CARNATIC_SEMITONES[jeeva[i]];
        if (pc !== undefined && restNotes[pc] === undefined) restNotes[pc] = 1.3;
      }
      vadi = CARNATIC_SEMITONES[vSw] ?? 7;
    }
    if (Object.values(names).includes("P") && restNotes[7] === undefined) {
      restNotes[7] = 1.0;
    }

    const pakadTokens = ragaInfo.pakad || ragaInfo.sanchara_notes || aro;
    return {
      up: ladder(aro),
      down: ladder(ava),
      names,
      restNotes,
      vadi,
      pakad: pakadTokens.map((s) => swarToSemitone(s, tradition)),
    };
  }

  function swarName(pitch, scale) {
    const oct = Math.floor(pitch / 12);
    const suf = oct < 0 ? "." : oct > 0 ? "'" : "";
    return (scale.names[mod12(pitch)] || "S") + suf;
  }

  function stepOnLadder(pitch, move, ladder) {
    if (move > 0) {
      const reach = ladder.filter((p) => p > pitch);
      return reach.length >= move ? reach[move - 1] : null;
    }
    const reach = ladder.filter((p) => p < pitch).reverse();
    const k = Math.abs(move);
    return reach.length >= k ? reach[k - 1] : null;
  }

  const CELLS = {
    2: [[2], [1, 1]],
    3: [[3], [2, 1], [1, 2], [1, 1, 1]],
    4: [[4], [2, 2], [3, 1], [2, 1, 1], [1, 1, 2], [1, 1, 1, 1]],
    6: [[6], [4, 2], [2, 2, 2], [4, 1, 1], [2, 1, 1, 2], [2, 2, 1, 1]],
    8: [[4, 4], [4, 2, 2], [2, 2, 4], [2, 2, 2, 2], [2, 2, 2, 1, 1], [2, 1, 1, 2, 1, 1],
        [1, 1, 2, 1, 1, 2], [1, 1, 1, 1, 2, 1, 1], [1, 1, 1, 1, 1, 1, 1, 1]],
  };

  function groupSizes(length, rate, syncopation, rng) {
    if (length < 8) {
      return length >= 4 ? [length - 2, 2] : [length];
    }
    if (rng.random() > syncopation || (length === 8 && rate < 0.4)) {
      const fours = Math.floor(length / 4);
      const out = [];
      for (let i = 0; i < Math.floor((fours - 1) / 2); i++) out.push(8);
      if (fours % 2 === 0) out.push(4);
      out.push(4);
      return out;
    }
    const pulse = (rate > 0.45 || length === 8) ? 1 : 2;
    const n = Math.floor(length / pulse);
    let sizes;
    if (n % 3 === 0) {
      sizes = Array(Math.floor(n / 3)).fill(3);
    } else if (n % 3 === 1) {
      sizes = Array(Math.max(0, Math.floor(n / 3) - 1)).fill(3).concat([4]);
    } else {
      sizes = Array(Math.floor(n / 3)).fill(3).concat([2]);
    }
    if (rng.random() < 0.4 && sizes.length > 1) {
      let head, tail;
      if (n % 3 === 2) {
        head = sizes.slice(1);
        tail = sizes.slice(0, 1);
      } else {
        head = sizes.slice(0, -1);
        tail = sizes.slice(-1);
      }
      sizes = rng.permutation(head).concat(tail);
    }
    return sizes.map((s) => s * pulse);
  }

  function makeRhythm(length, rate, syncopation, rng) {
    const sizes = groupSizes(length, rate, syncopation, rng);
    const groups = [];
    for (let i = 0; i < sizes.length - 1; i++) {
      const sz = sizes[i];
      const cells = CELLS[sz] || [[sz]];
      const weights = cells.map((c) => Math.exp(-12.0 * Math.abs(c.length / sz - rate)));
      const sumW = weights.reduce((a, b) => a + b, 0);
      groups.push(rng.choice(cells, weights.map((w) => w / sumW)).slice());
    }
    groups.push([sizes[sizes.length - 1]]);
    return groups;
  }

  function rhythmWithCount(count, length, syncopation, rng) {
    for (let iter = 0; iter < 300; iter++) {
      const groups = makeRhythm(length, count / length, syncopation, rng);
      const total = groups.reduce((acc, g) => acc + g.length, 0);
      if (total === count) return groups;
    }
    const even = Math.max(1, Math.floor(length / count));
    if (count <= 1) return [[length]];
    return [Array(count - 1).fill(even), [Math.max(1, length - even * (count - 1))]];
  }

  const SHAPES = [
    "arch", "valley", "rise", "fall", "hover",
    "zigzag_up", "zigzag_down", "palta_up", "palta_down",
    "skip_up", "skip_down", "leap_arch", "gamak_burst",
  ];

  const ADVENTUROUS_SHAPES = new Set(["skip_up", "skip_down", "leap_arch", "gamak_burst"]);

  function shapeMoves(shape, groups) {
    const counts = groups.map((g) => g.length);
    const n = counts.reduce((a, b) => a + b, 0) - 1;
    if (n <= 0) return [];
    if (shape === "arch") {
      const rising = Math.floor((n + 1) / 2);
      return Array(rising).fill(1).concat(Array(n - rising).fill(-1));
    }
    if (shape === "valley") {
      const falling = Math.floor((n + 1) / 2);
      return Array(falling).fill(-1).concat(Array(n - falling).fill(1));
    }
    if (shape === "leap_arch") {
      const rising = Math.floor((n + 1) / 2);
      const upPat = [2, 2, 1];
      const dnPat = [-1, -2, -1];
      const out = [];
      for (let i = 0; i < rising; i++) out.push(upPat[i % upPat.length]);
      for (let i = 0; i < n - rising; i++) out.push(dnPat[i % dnPat.length]);
      return out;
    }
    if (shape === "palta_up" || shape === "palta_down") {
      const way = shape === "palta_up" ? 1 : -1;
      const moves = [];
      for (let idx = 0; idx < counts.length - 1; idx++) {
        const c = counts[idx];
        if (c === 1) moves.push(way);
        else if (c === 2) moves.push(2 * way, -way);
        else {
          for (let k = 0; k < c - 1; k++) moves.push(way);
          moves.push(-way * Math.min(c - 2, 2));
        }
      }
      return moves;
    }
    const patterns = {
      rise: [1],
      fall: [-1],
      hover: [1, -1, -1, 1],
      zigzag_up: [1, 1, -1],
      zigzag_down: [-1, -1, 1],
      skip_up: [2, 2, -1],
      skip_down: [-2, -2, 1],
      gamak_burst: [1, -1, 2, -1, 1, -2],
    };
    const pat = patterns[shape];
    const out = [];
    for (let i = 0; i < n; i++) out.push(pat[i % pat.length]);
    return out;
  }

  function lineTo(landing, shape, groups, scale) {
    const paltaLadder = shape === "palta_up" ? scale.up : shape === "palta_down" ? scale.down : null;
    const notes = [landing];
    const moves = shapeMoves(shape, groups).slice().reverse();
    for (const move of moves) {
      const ladder = paltaLadder || (move > 0 ? scale.up : scale.down);
      const before = stepOnLadder(notes[0], -move, ladder);
      if (before === null) return null;
      notes.unshift(before);
    }
    return notes;
  }

  function choosePhrase(groups, scale, low, high, rng, opts = {}) {
    const {
      previous = null,
      following = null,
      landings = null,
      energy = 0.5,
      adventure = 0.5,
      allowScaleLandings = false,
      avoid = [],
    } = opts;
    const targets = landings ? landings.slice() : [];
    if (!landings) {
      for (let p = low; p <= high; p++) {
        const pc = mod12(p);
        if (scale.restNotes[pc] !== undefined) {
          targets.push(p);
        } else if (allowScaleLandings && scale.names[pc] !== undefined) {
          targets.push(p);
        }
      }
    }
    let best = null;
    let bestScore = -1e9;
    const avoidSet = new Set(avoid);
    const noiseSpread = 0.9 + 0.75 * adventure;
    const bigLeapWeight = Math.max(0.25, 1.0 - 0.65 * adventure);

    for (const shape of SHAPES) {
      for (const landing of targets) {
        const notes = lineTo(landing, shape, groups, scale);
        if (!notes) continue;
        const minN = Math.min(...notes);
        const maxN = Math.max(...notes);
        if (minN < low || maxN > high) continue;

        const restW = scale.restNotes[mod12(landing)];
        let score = (restW !== undefined ? restW : 0.45) + rng.normal(0, noiseSpread);
        const meanN = notes.reduce((a, b) => a + b, 0) / notes.length;
        score -= (0.15 - 0.06 * adventure) * Math.abs(meanN - (low + high) / 2.0);
        score -= 1.5 * ((avoidSet.has(shape) ? 1 : 0) + (avoidSet.has(landing) ? 1 : 0));
        if (shape.startsWith("palta")) score += 1.5 * energy;
        if (ADVENTUROUS_SHAPES.has(shape)) {
          score += adventure >= 0.35 ? (1.45 * adventure) : -1.5;
        }
        if (shape === "hover" && notes.length > 6) score -= 2.0;

        for (const [near, edge] of [[previous, notes[0]], [following, notes[notes.length - 1]]]) {
          if (near !== null && near !== undefined) {
            const leap = Math.abs(edge - near);
            score -= leap === 0 ? 1.0 : ((0.1 - 0.04 * adventure) * leap + bigLeapWeight * Math.max(0, leap - 5));
          }
        }
        if (score > bestScore) {
          bestScore = score;
          best = [notes, shape];
        }
      }
    }
    if (!best) {
      if (low <= LOWEST && high >= HIGHEST) {
        // Guaranteed fallback: stay on resting tone
        const nCount = groups.reduce((acc, g) => acc + g.length, 0);
        return [Array(nCount).fill(0), "hover"];
      }
      return choosePhrase(groups, scale, Math.max(LOWEST, low - 2), Math.min(HIGHEST, high + 2), rng, opts);
    }
    return best;
  }

  function phraseBlocks(grouping) {
    const blocks = [];
    let current = 0;
    for (const size of grouping) {
      current += size;
      if (current >= 3) {
        blocks.push(current * STEPS);
        current = 0;
      }
    }
    if (current) blocks[blocks.length - 1] += current * STEPS;
    if (blocks.length === 1 && blocks[0] >= 8) {
      return [blocks[0] - 4, 4];
    }
    return blocks;
  }

  function tihaiPlan(length) {
    const phrase = Math.max(2, Math.floor(Math.floor(length / 4) / 2) * 2);
    return [phrase, Math.floor((length - phrase) / 2)];
  }

  function nearestScalePitch(midiVal, saMidi, ladder) {
    const rel = Math.round(midiVal) - Math.round(saMidi);
    const cands = ladder.filter((p) => p >= LOWEST && p <= HIGHEST);
    if (!cands.length) return 0;
    return cands.reduce((best, p) => (Math.abs(p - rel) < Math.abs(best - rel) ? p : best), cands[0]);
  }

  // ============================================================================
  // 5. FULL IMPROVISATION COMPOSER (HINDUSTANI + CARNATIC + SHAKTI CHORDS)
  // ============================================================================
  function generateImprovisation(opts, catalog) {
    const tradition = String(opts.tradition || "hindustani").toLowerCase();
    const cat = catalog || root.IML_CATALOG;
    if (!cat || !cat[tradition]) throw new Error(`Catalog missing for tradition '${tradition}'`);

    const ragaKey = String(opts.raga || (tradition === "hindustani" ? "yaman" : "kalyani")).toLowerCase();
    const talaKey = String(opts.tala || (tradition === "hindustani" ? "teental" : "adi")).toLowerCase();
    const ragaInfo = cat[tradition].ragas.find((r) => r.key === ragaKey);
    const talaInfo = cat[tradition].talas.find((t) => t.key === talaKey);
    if (!ragaInfo) throw new Error(`Unknown ${tradition} raga '${ragaKey}'`);
    if (!talaInfo) throw new Error(`Unknown ${tradition} tala '${talaKey}'`);

    const cycles = Math.max(1, Math.min(100, Math.round(Number(opts.cycles ?? 6))));
    const bpm = Math.max(30, Math.min(240, Number(opts.bpm ?? 90)));
    const sa = String(opts.sa || "D3").trim();
    const density = Math.max(0, Math.min(1, Number(opts.density ?? 0.5)));
    const adventure = Math.max(0, Math.min(1, Number(opts.adventure ?? 0.5)));
    const chords = opts.chords !== undefined ? Boolean(opts.chords) : true;
    const seed = (opts.seed === null || opts.seed === undefined || opts.seed === "" || String(opts.seed).toLowerCase() === "random")
      ? (1 + Math.floor(Math.random() * 999999))
      : Math.max(0, Math.round(Number(opts.seed)));

    const saHz = parseRootHz(sa);
    const saMidi = Math.round(69 + 12 * Math.log2(saHz / 440.0));
    if (saMidi + LOWEST < GUITAR_LOW || saMidi + HIGHEST > GUITAR_HIGH) {
      throw new Error(`sa=${sa} puts notes outside guitar range (use A2 to G4).`);
    }

    const scale = buildScale(ragaInfo, tradition);
    const overrides = ragaInfo.shruti_overrides || {};
    const grouping = talaInfo.grouping.slice();
    const beats = grouping.reduce((a, b) => a + b, 0);
    const cycleSteps = beats * STEPS;
    const landmarkStarts = new Set();
    let acc = 0;
    for (const g of grouping) {
      landmarkStarts.add(acc * STEPS);
      acc += g;
    }

    const rng = createRng(seed);
    const stepSec = 60.0 / bpm / STEPS;
    const events = [];

    const ragaPcs = new Set(Object.keys(scale.names).map((k) => Number(k)));
    const chordPalette = chords
      ? buildRagaChordPalette(ragaPcs, scale.vadi, saMidi, saHz, sa, scale.names, tradition)
      : null;

    function addNote(step, steps, pitch, accentFlag, energy, section) {
      const onSam = (step % cycleSteps) === 0;
      const accent = Boolean(accentFlag || onSam);
      const velocity = Math.round(
        58 + 16 * energy + (accent ? 26 : 0) + (onSam ? 8 : 0) + rng.integers(-3, 4)
      );
      const sw = swarName(pitch, scale);
      const midiVal = saMidi + pitch;
      events.push({
        type: "note",
        swar: sw,
        note_name: midiToWesternNote(midiVal, saMidi, sa),
        freq: swarToHz(sw, saHz, tradition, overrides),
        midi: midiVal,
        step: Math.round(step),
        steps: Math.max(1, Math.round(steps)),
        start_sec: step * stepSec,
        dur_sec: Math.max(1, Math.round(steps)) * stepSec,
        velocity: Math.max(1, Math.min(127, velocity)),
        accent,
        label: sw,
        section,
        slide_from_hz: null,
      });
    }

    function addChord(step, steps, chord, accentFlag, energy, section, strum = "down") {
      const onSam = (step % cycleSteps) === 0;
      const accent = Boolean(accentFlag || onSam);
      const velocity = Math.max(52, Math.min(118, Math.round(
        64 + 14 * energy + (accent ? 18 : 0) + (onSam ? 6 : 0) + rng.integers(-3, 4)
      )));
      events.push(makeChordEvent(chord, step, Math.max(1, steps), stepSec, velocity, accent, section, strum));
    }

    const cadenceSec = tradition === "carnatic" ? "korvai" : "tihai";
    const aroSec = tradition === "carnatic" ? "arohanam" : "arohana";
    const avaSec = tradition === "carnatic" ? "avarohanam" : "avarohana";

    function addPhrase(start, groups, notes, energy, section, rest = 0) {
      let step = start, i = 0;
      for (const group of groups) {
        const groupSum = group.reduce((a, b) => a + b, 0);
        for (let j = 0; j < group.length; j++) {
          const st = group[j];
          const isLast = i === notes.length - 1;
          let accent = j === 0 && (
            (step % STEPS) !== 0 || group.length > 2 || (group.length === 2 && groupSum % 3 === 0)
          );
          if (isLast && st < STEPS) accent = false;
          accent = accent || landmarkStarts.has(step % cycleSteps);
          if (section === cadenceSec) accent = i === 0;
          addNote(step, isLast ? Math.max(1, st - rest) : st, notes[i], accent, energy, section);
          step += st;
          i++;
        }
      }
      if (events.length > 1 && notes.length > 1 && events[events.length - 1].steps >= 3 && rng.random() < 0.42) {
        if (Math.abs(notes[notes.length - 1] - notes[notes.length - 2]) <= 4) {
          events[events.length - 1].slide_from_hz = events[events.length - 2].freq;
        }
      }
    }

    // --- 1. Arohana & Avarohana ---
    const up = ragaInfo.arohana.map((s) => swarToSemitone(s, tradition));
    const down = ragaInfo.avarohana.map((s) => swarToSemitone(s, tradition));
    const scaleCycles = Math.ceil((up.length + down.length + 1) / beats);
    const scaleSteps = scaleCycles * cycleSteps;
    const sortedLandmarks = Array.from(landmarkStarts).sort((a, b) => a - b);
    const turns = [];
    for (let c = 0; c < scaleCycles; c++) {
      for (const v of sortedLandmarks) {
        const t = c * cycleSteps + v;
        if (up.length * STEPS < t && t <= scaleSteps - down.length * STEPS) turns.push(t);
      }
    }
    const turn = turns.length ? turns[0] : (up.length + 1) * STEPS;
    for (const [start, end, notes, name] of [[0, turn, up, aroSec], [turn, scaleSteps, down, avaSec]]) {
      for (let i = 0; i < notes.length; i++) {
        const step = start + i * STEPS;
        const st = i === notes.length - 1 ? Math.min(end - step, 4 * STEPS) : STEPS;
        addNote(step, st, notes[i], landmarkStarts.has(step % cycleSteps), 0.3, name);
      }
    }

    // --- 2. Recurring material: motif, refrain, tihai/korvai ---
    const blocks = phraseBlocks(grouping);
    const syncopation = 0.3 + 0.6 * adventure;
    const maxRate = Math.min(1.0, 10.0 * stepSec);
    const pakad = scale.pakad;
    const vadi = scale.vadi;

    const motifLen = Math.min(8, Math.max(4, blocks[0]));
    const motif = makeRhythm(motifLen, Math.min(maxRate, 0.5 + 0.3 * density), 1.0, rng);
    const motifShape = choosePhrase(motif, scale, LOWEST, 9, rng)[1];

    const lastBlock = blocks[blocks.length - 1];
    const refrainSteps = lastBlock >= 8 ? Math.min(lastBlock, rng.choice([8, 12])) : lastBlock;
    const refCount = Math.max(2, Math.min(refrainSteps, Math.floor(refrainSteps / 2) - rng.integers(0, 2)));
    const refrain = rhythmWithCount(refCount, refrainSteps, syncopation, rng);
    const refrainNotes = choosePhrase(refrain.concat([[1]]), scale, LOWEST, 9, rng, { landings: [vadi] })[0];

    const isShortTala = cycleSteps < 48 || blocks.length <= 2;
    const spanCycles = cycleSteps < 48 ? Math.max(2, Math.round(48 / cycleSteps)) : 1;

    const tihaiBlocks = (blocks.length >= 3)
      ? 2
      : (cycleSteps <= 40 ? blocks.length : 1);
    const tihaiSteps = blocks.slice(-tihaiBlocks).reduce((a, b) => a + b, 0);
    const [tihaiPhrase, tihaiPeriod] = tihaiPlan(tihaiSteps);
    const tCount = Math.max(2, Math.min(Math.min(5, tihaiPhrase), Math.floor(tihaiPhrase / 2) + rng.integers(0, 2)));
    const tihai = rhythmWithCount(tCount, tihaiPhrase, syncopation, rng);
    const tihaiNotes = pakad.length >= tCount + 1
      ? pakad.slice(-(tCount + 1))
      : choosePhrase(tihai.concat([[1]]), scale, LOWEST, 12, rng, { landings: [0] })[0];

    // --- 3. Improvised cycles (with multi-avartan spans for short talas, register shifts & pauses) ---
    const climax = Math.max(1, Math.round(0.7 * (cycles - 1)));
    let samNote = null;
    let lastNote = 0, lastShape = null;
    let lastChordKey = null;
    let chordsAdded = 0;
    let lastBlockWasChord = false;
    let lastCycleHadMotif = false;
    let lastBlockWasPause = false;
    let lastRegMode = "normal";

    for (let c = 0; c < cycles; c++) {
      const energy = c <= climax
        ? (0.1 + 0.9 * c / climax)
        : (1.0 - 0.6 * (c - climax) / Math.max(1, cycles - 1 - climax));
      const rate = Math.min(maxRate, (0.2 + 0.65 * energy) * (0.5 + density));
      const baseHigh = Math.round(7 + energy * (5 + 4 * adventure));
      const baseLow = Math.round(LOWEST + 9 * energy);
      const isFinal = c === cycles - 1;
      const section = c === 0
        ? (tradition === "carnatic" ? "sanchara" : "theme")
        : (c === climax ? "climax" : (c < climax ? "develop" : "return"));
      const toClimax = (c + 1 === climax) && climax >= 2 && !isFinal;
      const cycleStart = scaleSteps + c * cycleSteps;
      let step = cycleStart;

      // Multi-avartan phrasing: on short/non-Teental talas, only close with the refrain
      // at the end of a 2–4 cycle span (and even then, high adventure can occasionally spill over sam).
      const isSpanEnd = ((c + 1) % spanCycles === 0);
      let doRefrain = false;
      if (!isFinal && !toClimax) {
        if (c === 0) {
          doRefrain = spanCycles === 1 || cycles <= 2;
        } else if (isSpanEnd) {
          doRefrain = rng.random() > (isShortTala ? 0.28 * adventure : 0.32 * adventure);
        }
      }

      // Build this cycle's working blocks; on open (non-refrain) short-tala cycles at higher adventure,
      // occasionally fuse adjacent blocks into one sweeping continuous run.
      let cycleBlocks = blocks.slice();
      if (!isFinal && !toClimax && !doRefrain && c > 0 && cycleBlocks.length === 2 &&
          cycleSteps <= 40 && rng.random() < (0.22 + 0.35 * adventure)) {
        cycleBlocks = [cycleBlocks[0] + cycleBlocks[1]];
      }

      const reservedEndBlocks = isFinal ? tihaiBlocks : (toClimax || doRefrain ? 1 : 0);
      const nFree = Math.max(0, cycleBlocks.length - reservedEndBlocks);
      const nextStart = isFinal ? tihaiNotes[0] : (doRefrain ? refrainNotes[0] : null);

      // Avoid letting the motif monopolize every cycle on short talas
      let motifBlock = -1;
      if (nFree > 0) {
        if (c === 0 && nFree >= 2) {
          motifBlock = nFree - 1;
        } else if (c > 0 && !lastCycleHadMotif) {
          const motifProb = nFree >= 3 ? (0.62 - 0.15 * adventure) : (0.30 - 0.12 * adventure);
          if (rng.random() < Math.max(0.12, motifProb)) {
            motifBlock = rng.integers(0, nFree);
          }
        }
      }
      lastCycleHadMotif = motifBlock >= 0;

      // Occasional register contrast per cycle/block when improvising
      const pickBlockRegister = (allowContrast) => {
        if (!allowContrast || c === 0 || isFinal) return [baseLow, baseHigh];
        const contrastProb = (isShortTala ? 0.30 : 0.18) + 0.42 * adventure;
        if (rng.random() >= contrastProb) {
          lastRegMode = "normal";
          return [baseLow, baseHigh];
        }
        const modes = ["low", "high", "wide"].filter((m) => m !== lastRegMode);
        const mode = rng.choice(modes);
        lastRegMode = mode;
        if (mode === "low") return [LOWEST, Math.max(LOWEST + 7, Math.min(7, baseHigh - 4))];
        if (mode === "high") return [Math.min(HIGHEST - 7, Math.max(4, baseLow + 4)), HIGHEST];
        return [LOWEST, HIGHEST];
      };

      let bStart = 0;
      if (c === 0 && nFree > 0) {
        const used = (nFree >= 2 && cycleBlocks[1] >= 8) ? 2 : 1;
        const space = cycleBlocks.slice(0, used).reduce((a, x) => a + x, 0);
        const qLen = Math.max(2, Math.min(pakad.length, Math.floor(space / 2)));
        const quote = pakad.slice(-qLen);
        const half = (used === 2 && quote.length >= 4) ? Math.floor(quote.length / 2) : 0;
        const parts = half ? [quote.slice(0, half), quote.slice(half)] : [quote];
        for (let pi = 0; pi < parts.length; pi++) {
          const length = cycleBlocks[pi];
          const part = parts[pi].slice(-Math.max(1, Math.min(parts[pi].length, length)));
          const groups = rhythmWithCount(part.length, length, syncopation, rng);
          addPhrase(step, groups, part, energy, section, groups[groups.length - 1][0] >= 4 ? 2 : 0);
          step += length;
        }
        lastNote = quote[quote.length - 1];
        bStart = parts.length;
      }

      for (let b = bStart; b < nFree; b++) {
        let length = cycleBlocks[b], rest = 0;
        if (b === 0 && samNote !== null) {
          const hold = (length >= 16 && energy < 0.5) ? 8 : Math.min(4, Math.max(2, Math.floor(length / 2)));
          if (length - hold >= 2) {
            const samAsChord = chords && chordPalette &&
              (c === climax || chordsAdded === 0 || rng.random() < (0.48 + 0.16 * adventure));
            if (samAsChord) {
              const role = (c === climax || rng.random() < 0.72) ? "tonic" : "color";
              const ch = pickShaktiChord(chordPalette, rng, {
                preferRole: role,
                targetPc: mod12(samNote),
                allowBorrowed: c !== climax && adventure > 0.35,
                borrowedProb: 0.22 + 0.18 * adventure,
                avoidKey: lastChordKey,
              });
              if (ch) {
                addChord(step, hold, ch, true, energy, section, (hold >= 6 || c === climax) ? "roll" : "down");
                lastChordKey = ch.key;
                chordsAdded++;
              } else {
                addNote(step, hold, samNote, true, energy, section);
              }
            } else {
              addNote(step, hold, samNote, true, energy, section);
            }
            lastNote = samNote;
            step += hold;
            length -= hold;
          }
          samNote = null;
        } else if (b > 0 && length >= 6 && rng.random() < 0.35) {
          step += 2;
          length -= 2;
          if (length % 4 !== 0 && length >= 4) {
            const prevStep = stepOnLadder(lastNote, -1, scale.down);
            addNote(step, 2, prevStep !== null ? prevStep : lastNote, true, energy, section);
            lastNote = swarToSemitone(events[events.length - 1].swar, tradition);
            step += 2;
            length -= 2;
          }
        }

        // Dramatic pause (dam): let tanpura & tabla breathe for 1–2 beats before a burst,
        // or occasionally drop out for a short block at high adventure.
        const canPause = c > 0 && !isFinal && !(c === climax && b === 0) && b !== motifBlock && !lastBlockWasPause;
        const pauseProb = (isShortTala ? 0.14 : 0.08) + 0.22 * adventure;
        if (canPause && length >= 12 && rng.random() < pauseProb) {
          if (length <= 14 && rng.random() < (0.28 * adventure)) {
            // Full dramatic rhythmic breath: tabla & tanpura solo this short block
            step += length;
            lastBlockWasPause = true;
            lastBlockWasChord = false;
            lastShape = null;
            continue;
          }
          const pauseSteps = (length >= 16 && rng.random() < 0.5) ? 8 : 4;
          step += pauseSteps;
          length -= pauseSteps;
          lastBlockWasPause = true;
        } else {
          lastBlockWasPause = false;
        }

        const following = b === nFree - 1 ? nextStart : null;
        const [blkLow, blkHigh] = pickBlockRegister(following === null);
        const phraseLow = following !== null ? LOWEST : blkLow;
        const phraseHigh = following !== null ? Math.max(baseHigh, blkHigh) : blkHigh;
        const allowOpenLandings = following === null && adventure >= 0.45 && rng.random() < (0.45 * adventure);
        const blockRate = Math.min(maxRate, rate * (lastBlockWasPause ? 1.18 : (0.88 + 0.28 * rng.random())));

        // Shakti-inspired chordal punctuations & call-and-response
        const canChordInterlude = chords && chordPalette &&
          b !== motifBlock && length >= 8 && !lastBlockWasChord && (c >= 1 || b >= 2);
        let interludeProb = 0.28 + 0.22 * adventure;
        if (c >= 2 && chordsAdded < 2) interludeProb = 0.70;

        if (canChordInterlude && rng.random() < interludeProb) {
          const borrowedP = 0.34 + 0.36 * adventure;
          if (length >= 12 && rng.random() < 0.58) {
            // Style A: syncopated chord stab(s) + melodic answer
            const chordSpan = (length >= 14 && rng.random() < 0.5) ? 6 : 4;
            const ch1 = pickShaktiChord(chordPalette, rng, {
              preferRole: "color", targetPc: mod12(lastNote),
              allowBorrowed: true, borrowedProb: borrowedP, avoidKey: lastChordKey,
            });
            if (ch1) {
              if (chordSpan === 6 && rng.random() < 0.65) {
                addChord(step, 4, ch1, true, energy, section, "down");
                const ch2 = pickShaktiChord(chordPalette, rng, {
                  preferRole: "tonic", targetPc: 0, allowBorrowed: false, avoidKey: ch1.key,
                }) || ch1;
                addChord(step + 4, 2, ch2, false, energy, section, "up");
                lastChordKey = ch2.key;
                lastNote = nearestScalePitch(ch2.midis[ch2.midis.length - 1], saMidi, scale.down);
              } else {
                addChord(step, chordSpan, ch1, true, energy, section, "down");
                lastChordKey = ch1.key;
                lastNote = nearestScalePitch(ch1.midis[ch1.midis.length - 1], saMidi, scale.down);
              }
              chordsAdded++;
              step += chordSpan;
              length -= chordSpan;
            }
            const groups = makeRhythm(length, blockRate, syncopation, rng);
            const [notes, shape] = choosePhrase(groups, scale, phraseLow, phraseHigh, rng, {
              previous: lastNote, following, energy, adventure, allowScaleLandings: allowOpenLandings,
              avoid: [lastShape, lastNote],
            });
            lastShape = shape;
            if (groups[groups.length - 1][0] >= 4 && rng.random() < 0.55) rest = 2;
            addPhrase(step, groups, notes, energy, section, rest);
            lastNote = notes[notes.length - 1];
            step += length;
            lastBlockWasChord = false;
          } else {
            // Style B: 2-chord call-and-response harmonic interlude
            const ch1 = pickShaktiChord(chordPalette, rng, {
              preferRole: "color", targetPc: mod12(lastNote),
              allowBorrowed: true, borrowedProb: Math.min(0.85, borrowedP + 0.12), avoidKey: lastChordKey,
            });
            const ch2 = pickShaktiChord(chordPalette, rng, {
              preferRole: (ch1 && ch1.outside_raga) ? "tonic" : "color",
              targetPc: following !== null ? mod12(following) : 0,
              allowBorrowed: false, avoidKey: ch1 ? ch1.key : lastChordKey,
            });
            if (ch1 && ch2) {
              if (length >= 12 && rng.random() < 0.5) {
                const d1 = length >= 14 ? 6 : 4;
                const d2 = 2;
                const d3 = length - d1 - d2;
                addChord(step, d1, ch1, true, energy, section, "roll");
                addChord(step + d1, d2, ch1, false, energy * 0.9, section, "up");
                addChord(step + d1 + d2, Math.max(2, d3 - (d3 >= 6 ? 2 : 0)), ch2, true, energy, section, "down");
              } else {
                const d1 = Math.floor(length / 2);
                const d2 = length - d1;
                addChord(step, d1, ch1, true, energy, section, d1 >= 6 ? "roll" : "down");
                addChord(step + d1, Math.max(2, d2 - (d2 >= 6 ? 2 : 0)), ch2, true, energy, section, "down");
              }
              lastChordKey = ch2.key;
              chordsAdded += 2;
              lastNote = nearestScalePitch(ch2.midis[ch2.midis.length - 1], saMidi, scale.down);
              step += length;
              lastShape = null;
              lastBlockWasChord = true;
            } else {
              const groups = makeRhythm(length, blockRate, syncopation, rng);
              const [notes, shape] = choosePhrase(groups, scale, phraseLow, phraseHigh, rng, {
                previous: lastNote, following, energy, adventure, allowScaleLandings: allowOpenLandings,
                avoid: [lastShape, lastNote],
              });
              lastShape = shape;
              addPhrase(step, groups, notes, energy, section, rest);
              lastNote = notes[notes.length - 1];
              step += length;
              lastBlockWasChord = false;
            }
          }
        } else if (b === motifBlock && length >= motifLen) {
          const nCopies = Math.floor(length / motifLen);
          for (let k = 0; k < nCopies; k++) {
            let groups = motif;
            if (k === nCopies - 1) {
              groups = motif.slice(0, -1).concat([[motif[motif.length - 1][0] + length - motifLen * nCopies]]);
            }
            const options = [];
            for (let landing = phraseLow; landing <= phraseHigh; landing++) {
              const notes = lineTo(landing, motifShape, groups, scale);
              if (scale.names[mod12(landing)] === undefined || !notes || Math.min(...notes) < LOWEST) continue;
              if (Math.max(...notes) > HIGHEST || (k === nCopies - 1 && scale.restNotes[mod12(landing)] === undefined)) continue;
              const leaps = [Math.abs(notes[0] - lastNote)];
              if (following !== null && k === nCopies - 1) leaps.push(Math.abs(landing - following));
              let near = leaps.reduce((s, lp) => s + lp + 2 * Math.max(0, lp - 5), 0);
              near += landing === lastNote ? 6 : 0;
              const meanN = notes.reduce((a, x) => a + x, 0) / notes.length;
              near += 0.6 * Math.abs(meanN - (phraseLow + phraseHigh) / 2.0);
              options.push([near + rng.normal(0, 1.5), notes]);
            }
            let notes;
            if (options.length) {
              options.sort((a, b) => a[0] - b[0]);
              notes = options[0][1];
            } else {
              notes = choosePhrase(groups, scale, phraseLow, phraseHigh, rng, {
                previous: lastNote, following, energy, adventure,
              })[0];
            }
            addPhrase(step, groups, notes, energy, section);
            lastNote = notes[notes.length - 1];
            step += motifLen;
          }
          step += length - motifLen * nCopies;
          lastShape = null;
          lastBlockWasChord = false;
        } else {
          // For long fused blocks (e.g. 32-40 steps), split into 2 linked sub-phrases for breathing
          const subLengths = length > 24 ? [Math.floor(length / 2), length - Math.floor(length / 2)] : [length];
          for (let si = 0; si < subLengths.length; si++) {
            const subLen = subLengths[si];
            const isSubLast = si === subLengths.length - 1;
            const groups = makeRhythm(subLen, blockRate, syncopation, rng);
            const [notes, shape] = choosePhrase(groups, scale, phraseLow, phraseHigh, rng, {
              previous: lastNote,
              following: isSubLast ? following : null,
              energy,
              adventure,
              allowScaleLandings: allowOpenLandings || !isSubLast,
              avoid: [lastShape, lastNote],
            });
            lastShape = shape;
            const subRest = (groups[groups.length - 1][0] >= 4 && rng.random() < 0.6) ? 2 : 0;
            addPhrase(step, groups, notes, energy, section, subRest);
            lastNote = notes[notes.length - 1];
            step += subLen;
          }
          lastBlockWasChord = false;
        }
      }

      // --- Cycle ending ---
      if (isFinal) {
        for (let k = 0; k < 3; k++) {
          const start = cycleStart + cycleSteps - tihaiSteps + k * tihaiPeriod;
          addPhrase(start, tihai, tihaiNotes.slice(0, -1), 0.5 + 0.2 * k, cadenceSec);
          if (k < 2) {
            const gap = Math.max(1, tihaiPeriod - tihaiPhrase);
            addNote(start + tihaiPhrase, gap, tihaiNotes[tihaiNotes.length - 1], true, 0.5 + 0.2 * k, cadenceSec);
          }
        }
      } else if (toClimax) {
        const groups = makeRhythm(lastBlock, rate, syncopation, rng);
        const notes = choosePhrase(groups.concat([[1]]), scale, LOWEST, HIGHEST, rng, {
          previous: lastNote, landings: [12], energy, adventure, avoid: ["fall", "valley", "hover"],
        })[0];
        addPhrase(step, groups, notes.slice(0, -1), energy, section);
        samNote = notes[notes.length - 1];
      } else if (doRefrain) {
        const start = cycleStart + cycleSteps - refrainSteps;
        if (events.length && start - step > 4) {
          const lastEv = events[events.length - 1];
          lastEv.steps = Math.max(1, start - 4 - lastEv.step);
          lastEv.dur_sec = lastEv.steps * stepSec;
        }
        addPhrase(start, refrain, refrainNotes.slice(0, -1), energy, section);
        samNote = refrainNotes[refrainNotes.length - 1];
      } else {
        // Open multi-avartan flow: carry momentum smoothly across sam into the next cycle!
        samNote = null;
      }
    }

    // --- 4. Final Sam ---
    const finalStep = scaleSteps + cycles * cycleSteps;
    const finalChord = (chords && chordPalette)
      ? pickShaktiChord(chordPalette, rng, { preferRole: "tonic", targetPc: 0, allowBorrowed: false })
      : null;
    if (finalChord) {
      addChord(finalStep, 4 * STEPS, finalChord, true, 0.85, "final sam", "roll");
    } else {
      addNote(finalStep, 4 * STEPS, 0, true, 0.8, "final sam");
    }

    const tabData = eventsToTabData(events, grouping);
    const fingerings = tabData.fingerings;
    const slimEvents = events.map((e, idx) => {
      const fg = fingerings[idx] || {};
      return {
        type: e.type,
        swar: e.swar,
        note_name: e.note_name,
        midi: e.midi,
        freq: e.freq,
        velocity: e.velocity,
        chord_name: e.chord_name || null,
        chord_notes: e.chord_notes || null,
        chord_swars: e.chord_swars || null,
        chord_midis: e.chord_midis || null,
        chord_freqs: e.chord_freqs || null,
        chord_role: e.chord_role || null,
        strum: e.strum || null,
        outside_raga: Boolean(e.outside_raga),
        start_sec: Number(e.start_sec.toFixed(4)),
        dur_sec: Number(e.dur_sec.toFixed(4)),
        accent: Boolean(e.accent),
        section: e.section,
        step: e.step,
        steps: e.steps,
        slide: Boolean(e.slide_from_hz),
        slide_from_hz: e.slide_from_hz || null,
        label: e.label,
        string_name: fg.string_name,
        string_num: fg.string_num,
        fret: fg.fret,
        chord_frets: fg.chord_notes || null,
      };
    });

    const lastEv = events[events.length - 1];
    const durationSec = Number((lastEv.start_sec + lastEv.dur_sec).toFixed(2));
    const hasPa = Object.values(scale.names).includes("P");

    return {
      engine: "client-js",
      tradition,
      raga: ragaKey,
      tala: talaKey,
      raga_name: ragaInfo.name,
      tala_name: talaInfo.name,
      sa,
      sa_hz: saHz,
      sa_midi: saMidi,
      has_pa: hasPa,
      chords,
      seed,
      bpm,
      cycles,
      note_count: events.length,
      chord_count: events.filter((e) => e.type === "chord").length,
      accent_count: events.filter((e) => e.accent).length,
      duration_sec: durationSec,
      grouping,
      tala_meta: {
        tradition,
        key: talaKey,
        beats,
        grouping,
        pattern: (talaInfo.pattern || []).slice(),
        scale_cycles: scaleCycles,
        cycles,
        cycle_sec: cycleSteps * stepSec,
        groove_start_sec: scaleSteps * stepSec,
        final_sam_sec: finalStep * stepSec,
        bpm,
      },
      notation: notesToText(events, grouping),
      guitar_tab: {
        tuning_label: tabData.tuning_label,
        text: tabData.text,
      },
      events: slimEvents,
    };
  }

  // ============================================================================
  // 6. CYCLE TEXT GRID & 6-STRING GUITAR TABLATURE (VITERBI DP + CHORDS)
  // ============================================================================
  function notesToText(events, grouping) {
    if (!events.length) return "";
    const cycleSteps = grouping.reduce((a, b) => a + b, 0) * STEPS;
    const last = events[events.length - 1].step + events[events.length - 1].steps;
    const totalSlots = Math.ceil(last / STEPS) * STEPS;
    const slots = Array(totalSlots).fill("_");
    for (const ev of events) {
      for (let s = ev.step; s < Math.min(totalSlots, ev.step + ev.steps); s++) slots[s] = "-";
      const tok = ev.type === "chord" ? `[${ev.chord_name}]` : ev.swar;
      slots[ev.step] = (ev.accent ? ">" : "") + tok;
    }
    const sections = {};
    for (let i = events.length - 1; i >= 0; i--) {
      sections[Math.floor(events[i].step / cycleSteps)] = events[i].section;
    }
    const lines = [];
    const totalCycles = Math.ceil(slots.length / cycleSteps);
    for (let c = 0; c < totalCycles; c++) {
      let step = c * cycleSteps;
      const parts = [];
      for (const size of grouping) {
        const beats = [];
        for (let s = step; s < step + size * STEPS; s += STEPS) {
          const slice = slots.slice(s, s + STEPS);
          if (slice.length) beats.push(slice.join(" "));
        }
        parts.push(beats.join("  "));
        step += size * STEPS;
      }
      const sec = (sections[c] || "").padEnd(10, " ");
      lines.push(`${String(c + 1).padStart(2, " ")} ${sec} ${parts.filter(Boolean).join("  |  ")}`);
    }
    return lines.join("\n");
  }

  function candidatePositions(midiNote, tuning = STANDARD_TUNING, maxFret = MAX_FRET) {
    const pos = [];
    for (let sIdx = 0; sIdx < tuning.length; sIdx++) {
      const fret = midiNote - tuning[sIdx][1];
      if (fret >= 0 && fret <= maxFret) pos.push([sIdx, fret]);
    }
    if (!pos.length) {
      let bestS = 0, bestDist = Infinity;
      for (let sIdx = 0; sIdx < tuning.length; sIdx++) {
        const openM = tuning[sIdx][1];
        const d = Math.min(Math.abs(midiNote - openM), Math.abs(midiNote - (openM + maxFret)));
        if (d < bestDist) { bestDist = d; bestS = sIdx; }
      }
      pos.push([bestS, Math.max(0, Math.min(maxFret, midiNote - tuning[bestS][1]))]);
    }
    return pos;
  }

  function assignFingerings(events, tuning = STANDARD_TUNING, maxFret = MAX_FRET) {
    if (!events.length) return [];
    const cands = events.map((ev) => candidatePositions(Math.round(ev.midi), tuning, maxFret));
    const n = events.length;
    const dp = [cands[0].map(([sIdx, fret]) => 0.25 * fret + (fret <= 7 ? 0 : 0.4 * (fret - 7)) + 0.15 * Math.abs(sIdx - 2.5))];
    const parent = [Array(cands[0].length).fill(-1)];

    for (let i = 1; i < n; i++) {
      const ev = events[i], prevEv = events[i - 1];
      const isSlide = Boolean(ev.slide_from_hz);
      const sameSec = ev.section === prevEv.section;
      const gap = ev.step - (prevEv.step + prevEv.steps);
      const breath = gap >= 2 || !sameSec;
      const curCosts = [], curParents = [];

      for (const [sIdx, fret] of cands[i]) {
        let baseCost = 0.18 * fret + (fret <= 9 ? 0 : 0.35 * (fret - 9));
        if (isSlide && fret === 0) baseCost += 2.5;
        let bestCost = Infinity, bestP = 0;
        for (let pIdx = 0; pIdx < cands[i - 1].length; pIdx++) {
          const [psIdx, pfret] = cands[i - 1][pIdx];
          let trans = 0;
          const sJump = Math.abs(sIdx - psIdx);
          if (isSlide) {
            if (sIdx === psIdx) {
              trans += 0.15 * Math.abs(fret - pfret) + (pfret === 0 ? 1.5 : 0);
            } else {
              trans += 14.0 + 1.5 * sJump;
            }
          } else {
            let fShift = (fret === 0 || pfret === 0) ? 0.25 * Math.abs(fret - pfret) : Math.abs(fret - pfret);
            if (breath) fShift *= 0.45;
            trans += 0.65 * fShift + 1.1 * Math.max(0, fShift - 3.5);
            trans += 0.55 * sJump + 0.5 * Math.max(0, sJump - 1);
            if (Math.round(ev.midi) === Math.round(prevEv.midi) && sIdx !== psIdx) trans += 3.0;
          }
          const tot = dp[i - 1][pIdx] + baseCost + trans;
          if (tot < bestCost) { bestCost = tot; bestP = pIdx; }
        }
        curCosts.push(bestCost);
        curParents.push(bestP);
      }
      dp.push(curCosts);
      parent.push(curParents);
    }

    let idx = 0;
    for (let j = 1; j < dp[n - 1].length; j++) {
      if (dp[n - 1][j] < dp[n - 1][idx]) idx = j;
    }
    const chosen = Array(n);
    for (let i = n - 1; i >= 0; i--) {
      chosen[i] = cands[i][idx];
      idx = parent[i][idx];
    }

    return chosen.map(([sIdx, fret], i) => {
      const ev = events[i];
      if (ev.chord_midis && ev.chord_midis.length) {
        let anchor = 3;
        if (i > 0 && !events[i - 1].chord_midis) anchor = chosen[i - 1][1];
        else if (i + 1 < n && !events[i + 1].chord_midis) anchor = chosen[i + 1][1];
        const voicing = findChordVoicing(ev.chord_midis, tuning, Math.min(15, maxFret), 4, anchor)
          || findChordVoicing(ev.chord_midis, tuning, maxFret, 5, anchor);
        if (voicing) {
          const chordNotes = voicing.map(([cs, cf]) => ({
            string_idx: cs, string_num: cs + 1, string_name: tuning[cs][0], fret: cf,
          }));
          const [rs, rf] = voicing[0];
          return {
            index: i, is_chord: true, chord_name: ev.chord_name || "",
            chord_notes: chordNotes, string_idx: rs, string_num: rs + 1,
            string_name: tuning[rs][0], fret: rf, slide: "",
          };
        }
      }
      let slide = "";
      if (i > 0 && ev.slide_from_hz) {
        if (ev.midi > events[i - 1].midi) slide = "/";
        else if (ev.midi < events[i - 1].midi) slide = "\\";
      }
      return {
        index: i, is_chord: false, chord_name: null, chord_notes: null,
        string_idx: sIdx, string_num: sIdx + 1, string_name: tuning[sIdx][0], fret, slide,
      };
    });
  }

  function padToken(tok, width, fill = "-") {
    return tok.length >= width ? tok.slice(0, width) : tok + fill.repeat(width - tok.length);
  }

  function eventsToTabData(events, grouping, colWidth = 3) {
    const fingerings = assignFingerings(events);
    const tuningLabel = STANDARD_TUNING.slice().reverse().map(([n]) => n).join(" ") + " (Standard)";
    if (!events.length) return { tuning_label: tuningLabel, fingerings: [], text: "" };

    const beatsPerCycle = grouping.reduce((a, b) => a + b, 0);
    const cycleSteps = beatsPerCycle * STEPS;
    const lastStep = Math.max(...events.map((e) => e.step + e.steps));
    const totalCycles = Math.ceil(lastStep / cycleSteps);

    const byStep = new Map();
    const secByCycle = {};
    for (let i = 0; i < events.length; i++) {
      byStep.set(events[i].step, [i, events[i], fingerings[i]]);
    }
    for (let i = events.length - 1; i >= 0; i--) {
      secByCycle[Math.floor(events[i].step / cycleSteps)] = events[i].section || "";
    }

    const blocks = [
      `Tuning: ${tuningLabel}   |   Legend: / slide up, \\ slide down (meend), > accent`,
      "",
    ];

    for (let c = 0; c < totalCycles; c++) {
      const cStart = c * cycleSteps, cEnd = cStart + cycleSteps;
      let anyInCycle = false;
      for (const s of byStep.keys()) { if (s >= cStart && s < cEnd) { anyInCycle = true; break; } }
      if (!anyInCycle) continue;

      const sec = secByCycle[c] || "";
      const header = `Cycle ${c + 1}` + (sec ? `  [${sec}]` : "");
      const swarCells = [];
      const stringRows = STANDARD_TUNING.map(() => []);

      let cursor = cStart;
      for (let vIdx = 0; vIdx < grouping.length; vIdx++) {
        if (vIdx > 0) {
          swarCells.push({ text: "|", idx: null });
          for (let s = 0; s < STANDARD_TUNING.length; s++) stringRows[s].push("|");
        }
        const vSteps = grouping[vIdx] * STEPS;
        for (let off = 0; off < vSteps; off++) {
          const step = cursor + off;
          if (off > 0 && off % STEPS === 0) {
            swarCells.push({ text: " ", idx: null });
            for (let s = 0; s < STANDARD_TUNING.length; s++) stringRows[s].push("-");
          }
          const entry = byStep.get(step);
          if (!entry) {
            swarCells.push({ text: " ".repeat(colWidth), idx: null });
            for (let s = 0; s < STANDARD_TUNING.length; s++) stringRows[s].push("-".repeat(colWidth));
          } else {
            const [evIdx, ev, fg] = entry;
            if (fg.is_chord && fg.chord_notes) {
              const lbl = (ev.accent ? ">" : "") + (ev.chord_name || ev.swar);
              swarCells.push({ text: padToken(lbl, colWidth, " "), full_label: lbl, idx: evIdx });
              const byStr = new Map(fg.chord_notes.map((cn) => [cn.string_idx, cn.fret]));
              for (let s = 0; s < STANDARD_TUNING.length; s++) {
                stringRows[s].push(byStr.has(s) ? padToken(String(byStr.get(s)), colWidth, "-") : "-".repeat(colWidth));
              }
            } else {
              const tok = (ev.accent ? ">" : "") + ev.swar;
              swarCells.push({ text: padToken(tok, colWidth, " "), full_label: tok, idx: evIdx });
              const fTok = `${fg.slide}${fg.fret}`;
              for (let s = 0; s < STANDARD_TUNING.length; s++) {
                stringRows[s].push(s === fg.string_idx ? padToken(fTok, colWidth, "-") : "-".repeat(colWidth));
              }
            }
          }
        }
        cursor += vSteps;
      }

      const starts = [];
      let pos = 0;
      for (const cell of swarCells) { starts.push(pos); pos += cell.text.length; }
      const canvas = Array(pos + 12).fill(" ");
      for (let ci = 0; ci < swarCells.length; ci++) {
        const cell = swarCells[ci];
        const sc = starts[ci];
        if (cell.full_label) {
          let nextCol = canvas.length;
          for (let nxt = ci + 1; nxt < swarCells.length; nxt++) {
            const nc = swarCells[nxt];
            if (nc.idx !== null || nc.text.trim() === "|") {
              nextCol = Math.max(sc + cell.text.length, starts[nxt] - 1);
              break;
            }
          }
          const avail = Math.max(cell.text.length, nextCol - sc);
          const clipped = cell.full_label.slice(0, avail);
          for (let k = 0; k < clipped.length; k++) canvas[sc + k] = clipped[k];
        } else if (cell.text === "|") {
          canvas[sc] = "|";
        }
      }
      blocks.push(header);
      blocks.push("   " + canvas.join("").replace(/\s+$/, ""));
      for (let s = 0; s < STANDARD_TUNING.length; s++) {
        blocks.push(`${STANDARD_TUNING[s][0]}|-${stringRows[s].join("")}|`);
      }
      blocks.push("");
    }
    return { tuning_label: tuningLabel, fingerings, text: blocks.join("\n").trimEnd() + "\n" };
  }

  // ============================================================================
  // 7. CLIENT-SIDE STANDARD MIDI (.mid) & MUSICXML 4.0 GENERATORS
  // ============================================================================
  function encodeVlq(n) {
    const out = [n & 0x7F];
    n >>= 7;
    while (n > 0) {
      out.push((n & 0x7F) | 0x80);
      n >>= 7;
    }
    return out.reverse();
  }

  function writeMidiBytes(events, opts = {}) {
    const bpm = Number(opts.bpm || 90);
    const program = Number(opts.program ?? 24); // GM 24 = Acoustic Guitar (Nylon), 25 = Steel
    const playbackStrum = Boolean(opts.playbackStrum);
    const tpq = 480;
    const secPerTick = (60.0 / bpm) / tpq;
    const ch = 0;

    const msgs = [];
    // Tempo meta-event
    const usPerBeat = Math.round(60_000_000 / bpm);
    msgs.push([0, 0, [0xFF, 0x51, 0x03, (usPerBeat >> 16) & 0xFF, (usPerBeat >> 8) & 0xFF, usPerBeat & 0xFF]]);
    // Program change (Guitar patch) + warm volume/reverb CCs
    msgs.push([0, 1, [0xC0 | ch, Math.max(0, Math.min(127, program))]]);
    msgs.push([0, 2, [0xB0 | ch, 7, 112]]);  // Channel Volume
    msgs.push([0, 3, [0xB0 | ch, 91, 48]]); // Reverb Depth (warm acoustic hall)

    for (const ev of events) {
      const baseOn = Math.max(0, Math.round(ev.start_sec / secPerTick));
      const tOff = Math.max(baseOn + 24, Math.round((ev.start_sec + ev.dur_sec) / secPerTick));
      const vel = Math.max(1, Math.min(127, Math.round(ev.velocity || 90)));

      if (ev.chord_midis && ev.chord_midis.length) {
        const ordered = ev.strum === "up" ? ev.chord_midis.slice().reverse() : ev.chord_midis.slice();
        const spreadTicks = playbackStrum
          ? ({ roll: 26, down: 13, up: 10 }[ev.strum] || 13)
          : 0;
        for (let k = 0; k < ordered.length; k++) {
          const note = Math.max(21, Math.min(108, Math.round(ordered[k])));
          const sVel = playbackStrum
            ? Math.max(36, Math.min(122, Math.round(vel * (k === ordered.length - 1 ? 0.98 : k === 0 ? 0.92 : 0.84))))
            : vel;
          const onT = baseOn + k * spreadTicks;
          const offT = Math.max(onT + 24, tOff);
          msgs.push([onT, 5, [0x90 | ch, note, sVel]]);
          msgs.push([offT, 4, [0x80 | ch, note, 0]]);
        }
      } else {
        const note = Math.max(21, Math.min(108, Math.round(ev.midi)));
        msgs.push([baseOn, 5, [0x90 | ch, note, vel]]);
        // Subtle pitch-bend glide for meend in SpessaSynth playback
        if (playbackStrum && ev.slide_from_hz && ev.freq > 0) {
          const semis = 12 * Math.log2(ev.slide_from_hz / ev.freq);
          if (Math.abs(semis) >= 0.3 && Math.abs(semis) <= 4.5) {
            const clamped = Math.max(-2, Math.min(2, semis));
            const stepsPb = 8;
            const glideTicks = Math.min(Math.round(0.14 / secPerTick), Math.max(12, Math.floor((tOff - baseOn) * 0.45)));
            for (let p = 0; p <= stepsPb; p++) {
              const frac = p / stepsPb;
              const sCurve = 0.5 * (1 - Math.cos(Math.PI * frac));
              const curSemi = clamped * (1 - sCurve);
              const val = Math.max(0, Math.min(16383, Math.round(8192 + (curSemi / 2.0) * 8191)));
              const tick = baseOn + Math.round(frac * glideTicks);
              msgs.push([tick, 6, [0xE0 | ch, val & 0x7F, (val >> 7) & 0x7F]]);
            }
          }
        }
        msgs.push([tOff, 4, [0x80 | ch, note, 0]]);
      }
    }

    msgs.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
    const track = [];
    let lastTick = 0;
    for (const [tick, , raw] of msgs) {
      const delta = Math.max(0, tick - lastTick);
      for (const b of encodeVlq(delta)) track.push(b);
      for (const b of raw) track.push(b);
      lastTick = tick;
    }
    track.push(0x00, 0xFF, 0x2F, 0x00);

    const out = new Uint8Array(14 + 8 + track.length);
    const dv = new DataView(out.buffer);
    // MThd
    out.set([0x4D, 0x54, 0x68, 0x64], 0);
    dv.setUint32(4, 6);
    dv.setUint16(8, 0);
    dv.setUint16(10, 1);
    dv.setUint16(12, tpq);
    // MTrk
    out.set([0x4D, 0x54, 0x72, 0x6B], 14);
    dv.setUint32(18, track.length);
    out.set(track, 22);
    return out;
  }

  const XML_STEP_ALTER = [
    ["C", 0], ["C", 1], ["D", 0], ["E", -1], ["E", 0], ["F", 0],
    ["F", 1], ["G", 0], ["A", -1], ["A", 0], ["B", -1], ["B", 0],
  ];
  const DUR_TABLE = [
    [16, "whole", false], [12, "half", true], [8, "half", false],
    [6, "quarter", true], [4, "quarter", false], [3, "eighth", true],
    [2, "eighth", false], [1, "16th", false],
  ];

  function splitDurDivs(divs) {
    const out = [];
    let rem = Math.max(1, Math.round(divs));
    for (const [d] of DUR_TABLE) {
      while (rem >= d) { out.push(d); rem -= d; }
    }
    return out;
  }

  function xmlEsc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function writeMusicXmlString(events, opts = {}) {
    const bpm = Number(opts.bpm || 90);
    const grouping = opts.grouping || [4, 4, 4, 4];
    const beats = grouping.reduce((a, b) => a + b, 0);
    const beatsNum = beats % 4 === 0 ? 4 : beats;
    const beatType = 4;
    const measureDivs = beatsNum * STEPS;
    const title = opts.title || "Indian Music Lab Improvisation";

    const qEvents = events.slice().sort((a, b) => a.step - b.step).map((ev) => [ev.step, Math.max(1, ev.steps), ev]);
    for (let i = 0; i < qEvents.length - 1; i++) {
      if (qEvents[i + 1][0] <= qEvents[i][0]) qEvents[i + 1][0] = qEvents[i][0] + 1;
      else if (qEvents[i][0] + qEvents[i][1] > qEvents[i + 1][0]) qEvents[i][1] = Math.max(1, qEvents[i + 1][0] - qEvents[i][0]);
    }
    const totalDivs = qEvents.reduce((m, [s, d]) => Math.max(m, s + d), measureDivs);
    const nMeasures = Math.max(1, Math.ceil(totalDivs / measureDivs));
    const measures = Array.from({ length: nMeasures }, () => []);

    let cursor = 0;
    for (const [sDiv, dDiv, ev] of qEvents) {
      while (cursor < sDiv) {
        const mIdx = Math.floor(cursor / measureDivs);
        const chunk = Math.min(sDiv, (mIdx + 1) * measureDivs) - cursor;
        if (mIdx < nMeasures) measures[mIdx].push(["rest", chunk, null, false, false]);
        cursor += chunk;
      }
      let rem = dDiv, first = true;
      while (rem > 0 && Math.floor(cursor / measureDivs) < nMeasures) {
        const mIdx = Math.floor(cursor / measureDivs);
        const chunk = Math.min(rem, (mIdx + 1) * measureDivs - cursor);
        measures[mIdx].push(["note", chunk, ev, rem > chunk, !first]);
        cursor += chunk;
        rem -= chunk;
        first = false;
      }
    }
    const finalEnd = nMeasures * measureDivs;
    while (cursor < finalEnd) {
      const mIdx = Math.floor(cursor / measureDivs);
      const chunk = (mIdx + 1) * measureDivs - cursor;
      measures[mIdx].push(["rest", chunk, null, false, false]);
      cursor += chunk;
    }

    const durLookup = new Map(DUR_TABLE.map(([d, t, dot]) => [d, [t, dot]]));
    const lines = [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<score-partwise version="4.0">',
      `  <work><work-title>${xmlEsc(title)}</work-title></work>`,
      '  <part-list><score-part id="P1"><part-name>Guitar</part-name></score-part></part-list>',
      '  <part id="P1">',
    ];

    for (let m = 0; m < measures.length; m++) {
      lines.push(`    <measure number="${m + 1}">`);
      if (m === 0) {
        lines.push(
          "      <attributes>",
          `        <divisions>${STEPS}</divisions>`,
          "        <key><fifths>0</fifths></key>",
          `        <time><beats>${beatsNum}</beats><beat-type>${beatType}</beat-type></time>`,
          "        <clef><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>",
          "      </attributes>",
          '      <direction placement="above">',
          `        <direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>${Math.round(bpm)}</per-minute></metronome></direction-type>`,
          `        <sound tempo="${bpm.toFixed(1)}"/>`,
          "      </direction>"
        );
      }
      for (const [kind, chunkDivs, ev, tieStart, tieStop] of measures[m]) {
        const subs = splitDurDivs(chunkDivs);
        for (let p = 0; p < subs.length; p++) {
          const subD = subs[p];
          const isFirst = p === 0, isLast = p === subs.length - 1;
          const [nType, isDot] = durLookup.get(subD);
          const pitches = (kind === "note" && ev.chord_midis && ev.chord_midis.length)
            ? ev.chord_midis.slice().sort((a, b) => a - b)
            : (kind === "rest" ? [null] : [ev.midi]);
          const hasStop = kind === "note" && ((tieStop && isFirst) || !isFirst);
          const hasStart = kind === "note" && ((tieStart && isLast) || !isLast);

          for (let ci = 0; ci < pitches.length; ci++) {
            lines.push("      <note>");
            if (ci > 0) lines.push("        <chord/>");
            if (kind === "rest") {
              lines.push("        <rest/>");
            } else {
              const midi = Math.round(pitches[ci]);
              const [step, alter] = XML_STEP_ALTER[mod12(midi)];
              const oct = Math.floor(midi / 12) - 1;
              lines.push("        <pitch>");
              lines.push(`          <step>${step}</step>`);
              if (alter !== 0) lines.push(`          <alter>${alter}</alter>`);
              lines.push(`          <octave>${oct}</octave>`);
              lines.push("        </pitch>");
            }
            lines.push(`        <duration>${subD}</duration>`);
            if (hasStop) lines.push('        <tie type="stop"/>');
            if (hasStart) lines.push('        <tie type="start"/>');
            lines.push(`        <type>${nType}</type>`);
            if (isDot) lines.push("        <dot/>");

            const showMarks = kind === "note" && isFirst && !hasStop && ci === 0;
            if (hasStop || hasStart || (showMarks && (ev.accent || ev.slide))) {
              lines.push("        <notations>");
              if (hasStop) lines.push('          <tied type="stop"/>');
              if (hasStart) lines.push('          <tied type="start"/>');
              if (showMarks && ev.accent) lines.push("          <articulations><accent/></articulations>");
              if (showMarks && ev.slide) lines.push('          <slide type="start"/>');
              lines.push("        </notations>");
            }
            if (showMarks && ev.label) {
              lines.push(`        <lyric number="1"><syllabic>single</syllabic><text>${xmlEsc(ev.label)}</text></lyric>`);
            }
            lines.push("      </note>");
          }
        }
      }
      lines.push("    </measure>");
    }
    lines.push("  </part>", "</score-partwise>");
    return lines.join("\n") + "\n";
  }

  function buildRagaScalePreview(ragaInfo, tradition = "hindustani", sa = "D3", bpm = 108) {
    const trad = String(tradition || "hindustani").toLowerCase();
    const saHz = parseRootHz(sa || "D3");
    const saMidi = Math.round(69 + 12 * Math.log2(saHz / 440.0));
    const scale = buildScale(ragaInfo, trad);
    const overrides = ragaInfo.shruti_overrides || {};
    const aro = (ragaInfo.arohana || []).slice();
    const ava = (ragaInfo.avarohana || []).slice();
    const stepSec = 60.0 / Math.max(60, Math.min(180, Number(bpm) || 108)) / STEPS;

    const events = [];
    let step = 0;
    const pushSwar = (rawSwar, steps, section, accent, vel) => {
      const pitch = swarToSemitone(rawSwar, trad);
      const sw = swarName(pitch, scale);
      const midiVal = saMidi + pitch;
      events.push({
        type: "note",
        swar: sw,
        note_name: midiToWesternNote(midiVal, saMidi, sa),
        freq: swarToHz(sw, saHz, trad, overrides),
        midi: midiVal,
        step,
        steps,
        start_sec: step * stepSec,
        dur_sec: steps * stepSec,
        velocity: vel,
        accent,
        label: sw,
        section,
        slide_from_hz: null,
      });
      step += steps;
    };

    const aroSec = trad === "carnatic" ? "arohanam" : "arohana";
    const avaSec = trad === "carnatic" ? "avarohanam" : "avarohana";
    aro.forEach((sw, idx) => {
      const isEnd = idx === aro.length - 1;
      pushSwar(sw, isEnd ? 6 : 3, aroSec, idx === 0 || isEnd, isEnd ? 92 : 82);
    });
    // Brief breath at top Sa before descending
    step += 2;
    ava.forEach((sw, idx) => {
      const isEnd = idx === ava.length - 1;
      pushSwar(sw, isEnd ? 8 : 3, avaSec, idx === 0 || isEnd, isEnd ? 94 : 80);
    });

    const lastEv = events[events.length - 1];
    const durationSec = lastEv ? Number((lastEv.start_sec + lastEv.dur_sec).toFixed(2)) : 0;
    const hasPa = Object.values(scale.names).includes("P");

    return {
      tradition: trad,
      raga: ragaInfo.key,
      raga_name: ragaInfo.name,
      sa,
      sa_hz: saHz,
      sa_midi: saMidi,
      has_pa: hasPa,
      bpm: Number(bpm) || 108,
      duration_sec: durationSec,
      events,
    };
  }

  const api = {
    generateImprovisation,
    buildRagaScalePreview,
    writeMidiBytes,
    writeMusicXmlString,
    midiToWesternNote,
    pitchClassName,
    findChordVoicing,
    eventsToTabData,
    notesToText,
    parseRootHz,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.IMLComposer = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
