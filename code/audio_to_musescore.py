"""
audio_to_musescore.py — Transcribe Recorded Audio or Songs into MuseScore (.musicxml & .mid)
============================================================================================
Converts WAV (or MP3/OGG/FLAC when ffmpeg is installed on Ubuntu/Colab) into files you can
double-click or File -> Open directly inside MuseScore 4!

Three transcription modes:
  1. mode="melody"      (Built-in DSP, numpy+scipy only)
     Best for solo recordings: flamenco guitar lines, voice, bansuri, sitar, violin, humming.
     Uses YIN-inspired pitch tracking + onset segmentation + quantization -> .musicxml & .mid.
  2. mode="percussion"  (Built-in DSP, numpy+scipy only)
     Best for solo tabla, mridangam, cajon, or palmas!
     Detects onsets + classifies Bass (Bayan/Thom) vs Mid (Tin/Dhim) vs Crisp (Ti/Te/Ta),
     emitting an unpitched MuseScore percussion staff with accents.
  3. mode="polyphonic"  (Uses Spotify's AI `basic-pitch` when installed)
     Best for full songs, chords, piano, or multi-instrument mixes:
         pip install basic-pitch music21

Bonus:
  `bols_to_musescore(...)` converts any Hindustani or Carnatic bol/konnakol list directly
  into a MuseScore .musicxml file with syllables printed cleanly underneath each beat!

CLI Usage (Ubuntu / Terminal):
    python3 code/audio_to_musescore.py my_recording.wav --mode melody --bpm 110 --time-sig 4/4
    python3 code/audio_to_musescore.py tabla_jam.wav --mode percussion --bpm 138 --time-sig 7/8
    python3 code/audio_to_musescore.py full_song.mp3 --mode polyphonic
"""

import argparse
import math
import os
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from xml.dom import minidom
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, filtfilt, find_peaks

# Pitch spelling helpers (MIDI 60 = C4)
_STEP_ALTER = [
    ("C", 0), ("C", 1), ("D", 0), ("E", -1), ("E", 0), ("F", 0),
    ("F", 1), ("G", 0), ("A", -1), ("A", 0), ("B", -1), ("B", 0),
]

DIVISIONS = 4  # 4 MusicXML divisions per quarter note -> 1 division = 16th note

_DUR_TABLE = {
    16: ("whole",   False),
    12: ("half",    True),
    8:  ("half",    False),
    6:  ("quarter", True),
    4:  ("quarter", False),
    3:  ("eighth",  True),
    2:  ("eighth",  False),
    1:  ("16th",    False),
}


# ==============================================================================
# 1. AUDIO LOADING (WAV native + MP3/FLAC/OGG via ffmpeg)
# ==============================================================================
def load_audio_mono(audio_path, target_sr=22050):
    """Load WAV natively, or convert MP3/OGG/FLAC/M4A via ffmpeg, returning (sr, float32 mono)."""
    ext = os.path.splitext(audio_path)[1].lower()
    tmp_wav = None
    read_path = audio_path

    if ext != ".wav":
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                f"Cannot read '{ext}' without ffmpeg. On Ubuntu run: sudo apt install ffmpeg"
            )
        fd, tmp_wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", audio_path, "-ac", "1", "-ar", str(target_sr), tmp_wav],
            check=True,
        )
        read_path = tmp_wav

    try:
        sr, data = wavfile.read(read_path)
    finally:
        if tmp_wav and os.path.exists(tmp_wav):
            os.remove(tmp_wav)

    if data.ndim > 1:
        data = data.mean(axis=1)
    if np.issubdtype(data.dtype, np.integer):
        max_val = float(np.iinfo(data.dtype).max)
        data = data.astype(np.float32) / max_val
    else:
        data = data.astype(np.float32)

    # Simple integer/linear resample to target_sr for fast, reliable pitch tracking
    if sr != target_sr:
        n_out = int(round(len(data) * target_sr / sr))
        x_old = np.linspace(0, 1, len(data), endpoint=False)
        x_new = np.linspace(0, 1, n_out, endpoint=False)
        data = np.interp(x_new, x_old, data).astype(np.float32)
        sr = target_sr

    peak = np.max(np.abs(data))
    if peak > 1e-9:
        data = data / peak
    return sr, data


# ==============================================================================
# 2. YIN-STYLE PITCH TRACKING + ONSET / TEMPO ESTIMATION (PURE NUMPY/SCIPY)
# ==============================================================================
def _yin_pitch(frame, sr, fmin=75.0, fmax=1200.0, threshold=0.18):
    """Cumulative mean normalized difference function (YIN) F0 estimator for one frame."""
    n = len(frame)
    tau_min = max(2, int(sr / fmax))
    tau_max = min(n // 2, int(sr / fmin))
    if tau_max <= tau_min:
        return 0.0, 0.0

    # Fast FFT-based difference function d(tau)
    f_pad = np.zeros(2 * n)
    f_pad[:n] = frame
    spec = np.fft.rfft(f_pad)
    acf = np.fft.irfft(spec * np.conj(spec))[:tau_max + 1]
    sq = frame ** 2
    cum_sq = np.concatenate([[0.0], np.cumsum(sq)])
    # Energy of windows for each lag tau
    energy_0 = cum_sq[n - np.arange(tau_max + 1)]
    energy_tau = cum_sq[n] - cum_sq[np.arange(tau_max + 1)]
    diff = np.maximum(0.0, energy_0 + energy_tau - 2.0 * acf)

    cmndf = np.ones(tau_max + 1)
    running_sum = np.cumsum(diff[1:])
    idx = np.arange(1, tau_max + 1)
    cmndf[1:] = diff[1:] * idx / (running_sum + 1e-12)

    search = cmndf[tau_min:tau_max]
    below = np.where(search < threshold)[0]
    if len(below) > 0:
        tau = tau_min + below[0]
        while tau + 1 < tau_max and cmndf[tau + 1] < cmndf[tau]:
            tau += 1
    else:
        tau = tau_min + int(np.argmin(search))
        if cmndf[tau] > 0.35:
            return 0.0, 0.0

    # Parabolic interpolation around tau for sub-sample accuracy
    if 1 <= tau < tau_max:
        y0, y1, y2 = cmndf[tau - 1], cmndf[tau], cmndf[tau + 1]
        denom = (y0 - 2 * y1 + y2)
        shift = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-12 else 0.0
        tau_interp = tau + np.clip(shift, -0.5, 0.5)
    else:
        tau_interp = float(tau)

    freq = sr / max(1.0, tau_interp)
    confidence = max(0.0, 1.0 - cmndf[tau])
    return float(freq), float(confidence)


def _median_filter_1d(arr, k=5):
    pad = k // 2
    padded = np.pad(arr, pad, mode="edge")
    out = np.empty_like(arr)
    for i in range(len(arr)):
        out[i] = np.median(padded[i:i + k])
    return out


def _estimate_bpm_from_onsets(onset_times, min_bpm=60, max_bpm=190):
    """Estimate BPM from inter-onset intervals using a histogram of tempo candidates."""
    if len(onset_times) < 3:
        return 100.0
    iois = np.diff(onset_times)
    iois = iois[(iois > 0.12) & (iois < 1.5)]
    if len(iois) == 0:
        return 100.0
    bpms = 60.0 / iois
    # Fold octave tempos into [min_bpm, max_bpm]
    folded = []
    for b in bpms:
        while b < min_bpm:
            b *= 2.0
        while b > max_bpm:
            b /= 2.0
        folded.append(b)
    hist, edges = np.histogram(folded, bins=26, range=(min_bpm, max_bpm))
    best_bin = int(np.argmax(hist))
    return round(float(0.5 * (edges[best_bin] + edges[best_bin + 1])), 1)


def extract_melody_notes(audio_path, bpm=None, min_note_sec=0.09, energy_db=-32.0):
    """
    Transcribe a monophonic recording into a list of note events:
      [{"midi": 61, "start_sec": 0.0, "dur_sec": 0.5, "velocity": 92, "slide": False}, ...]
    """
    sr, y = load_audio_mono(audio_path, target_sr=22050)
    frame_len = 2048
    hop = 512
    n_frames = max(1, (len(y) - frame_len) // hop + 1)
    hop_sec = hop / sr

    rms = np.zeros(n_frames)
    midi_track = np.zeros(n_frames)
    conf_track = np.zeros(n_frames)

    for i in range(n_frames):
        seg = y[i * hop : i * hop + frame_len]
        rms[i] = float(np.sqrt(np.mean(seg ** 2) + 1e-12))
        f0, conf = _yin_pitch(seg, sr)
        if f0 > 0:
            midi_track[i] = 69.0 + 12.0 * math.log2(f0 / 440.0)
            conf_track[i] = conf

    rms_db = 20.0 * np.log10(rms / (np.max(rms) + 1e-12) + 1e-12)
    voiced = (rms_db > energy_db) & (conf_track > 0.55) & (midi_track > 24)

    # Smooth pitch contour on voiced frames
    smooth_midi = midi_track.copy()
    if np.any(voiced):
        v_idx = np.where(voiced)[0]
        smooth_midi[v_idx] = _median_filter_1d(midi_track[v_idx], k=5)

    # Energy-rise onset boost to split repeated notes on the same pitch
    rms_diff = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    onset_thresh = np.mean(rms_diff) + 2.2 * np.std(rms_diff)

    events = []
    in_note = False
    start_f = 0
    curr_pitches = []

    def _flush(end_f):
        dur_sec = (end_f - start_f) * hop_sec
        if dur_sec < min_note_sec or not curr_pitches:
            return
        p_arr = np.array(curr_pitches)
        med_midi = int(round(float(np.median(p_arr))))
        # Detect slide / meend if start pitch differs from stable tail by >= 1.5 semitones
        head = float(np.median(p_arr[:max(1, len(p_arr) // 4)]))
        tail = float(np.median(p_arr[len(p_arr) // 2:]))
        is_slide = abs(tail - head) >= 1.4
        vel = int(np.clip(55 + 65 * np.mean(rms[start_f:end_f]) / (np.max(rms) + 1e-9), 40, 120))
        events.append({
            "midi": med_midi,
            "start_sec": start_f * hop_sec,
            "dur_sec": dur_sec,
            "velocity": vel,
            "slide": is_slide,
        })

    for i in range(n_frames):
        if voiced[i]:
            if not in_note:
                in_note = True
                start_f = i
                curr_pitches = [smooth_midi[i]]
            else:
                curr_med = float(np.median(curr_pitches[-6:]))
                pitch_jump = abs(smooth_midi[i] - curr_med) >= 0.85
                re_attack = (rms_diff[i] > onset_thresh) and ((i - start_f) * hop_sec > 0.14)
                if pitch_jump or re_attack:
                    _flush(i)
                    start_f = i
                    curr_pitches = [smooth_midi[i]]
                else:
                    curr_pitches.append(smooth_midi[i])
        else:
            if in_note:
                _flush(i)
                in_note = False
                curr_pitches = []
    if in_note:
        _flush(n_frames)

    est_bpm = float(bpm) if bpm is not None else _estimate_bpm_from_onsets([e["start_sec"] for e in events])
    return events, est_bpm


def extract_percussion_hits(audio_path, bpm=None, min_gap_sec=0.08):
    """
    Detect percussion strikes (tabla/mridangam/palmas) and classify into 3 timbral tiers:
      - 'bass' (low spectral centroid -> Bayan / Dha / Thom, MIDI 36)
      - 'mid'  (mid resonant -> Tin / Dhin / Nam, MIDI 45)
      - 'high' (bright dry -> Ti / Te / Ta / Clap, MIDI 42)
    """
    sr, y = load_audio_mono(audio_path, target_sr=22050)
    win = 512
    hop = 128
    n_frames = max(1, (len(y) - win) // hop + 1)
    hop_sec = hop / sr

    # Spectral flux onset curve
    prev_mag = np.zeros(win // 2 + 1)
    flux = np.zeros(n_frames)
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    centroids = np.zeros(n_frames)
    energies = np.zeros(n_frames)

    hann = np.hanning(win)
    for i in range(n_frames):
        seg = y[i * hop : i * hop + win] * hann
        mag = np.abs(np.fft.rfft(seg))
        flux[i] = np.sum(np.maximum(0.0, mag - prev_mag))
        prev_mag = mag
        energies[i] = float(np.sqrt(np.mean(seg ** 2) + 1e-12))
        centroids[i] = float(np.sum(freqs * mag) / (np.sum(mag) + 1e-12))

    min_dist = max(1, int(min_gap_sec / hop_sec))
    prom = np.mean(flux) + 1.3 * np.std(flux)
    peaks, _ = find_peaks(flux, distance=min_dist, prominence=prom)

    onset_times = peaks * hop_sec
    est_bpm = float(bpm) if bpm is not None else _estimate_bpm_from_onsets(onset_times)

    hits = []
    max_e = np.max(energies) + 1e-9
    for p in peaks:
        window_slice = slice(p, min(n_frames, p + 4))
        c = float(np.mean(centroids[window_slice]))
        e = float(np.max(energies[window_slice]))
        if c < 900:
            cls, midi, label = "bass", 36, "Dha/Ge"
        elif c < 2200:
            cls, midi, label = "mid", 45, "Dhin/Tin"
        else:
            cls, midi, label = "high", 42, "Ti/Te"
        vel = int(np.clip(45 + 80 * (e / max_e), 45, 127))
        hits.append({
            "midi": midi,
            "start_sec": float(p * hop_sec),
            "dur_sec": 0.18,
            "velocity": vel,
            "accent": vel >= 95,
            "class": cls,
            "label": label,
        })
    return hits, est_bpm


# ==============================================================================
# 3. QUANTIZATION + MUSICXML 4.0 GENERATOR (OPENS DIRECTLY IN MUSESCORE!)
# ==============================================================================
def _split_duration_divs(divs):
    """Split an integer number of 16th-note divisions into standard MusicXML note durations."""
    out = []
    rem = max(1, int(divs))
    for d in sorted(_DUR_TABLE.keys(), reverse=True):
        while rem >= d:
            out.append(d)
            rem -= d
    return out


def _midi_to_pitch_xml(midi_note):
    pc = int(midi_note) % 12
    octave = (int(midi_note) // 12) - 1
    step, alter = _STEP_ALTER[pc]
    return step, alter, octave


def _prettify_xml(elem):
    rough = ET.tostring(elem, encoding="utf-8")
    return minidom.parseString(rough).toprettyxml(indent="  ", encoding="UTF-8").decode("utf-8")


def write_musicxml(events, bpm=100.0, time_sig=(4, 4), title="Transcribed Score",
                   percussion=False, out_xml="transcribed.musicxml"):
    """
    Quantize note/hit events onto a 16th-note rhythmic grid and write a valid MusicXML 4.0 file
    ready for File -> Open in MuseScore.
    """
    beats_num, beat_type = time_sig
    measure_divs = int(round(beats_num * (4.0 / beat_type) * DIVISIONS))
    div_sec = (60.0 / bpm) / DIVISIONS

    # Build quantized timeline of slots: [(start_div, dur_div, event)]
    q_events = []
    for ev in sorted(events, key=lambda x: x["start_sec"]):
        s_div = int(round(ev["start_sec"] / div_sec))
        d_div = max(1, int(round(ev["dur_sec"] / div_sec)))
        q_events.append([s_div, d_div, ev])

    # Prevent overlapping notes on a monophonic staff
    for i in range(len(q_events) - 1):
        s0, d0, _ = q_events[i]
        s1, _, _ = q_events[i + 1]
        if s1 <= s0:
            q_events[i + 1][0] = s0 + 1
        elif s0 + d0 > s1:
            q_events[i][1] = max(1, s1 - s0)

    # Expand into measures filled with notes + rests
    total_divs = max((s + d for s, d, _ in q_events), default=measure_divs)
    n_measures = max(1, math.ceil(total_divs / measure_divs))

    # Map items into measures cleanly (splitting across barlines if needed)
    measures = [[] for _ in range(n_measures)]
    cursor = 0
    for s_div, d_div, ev in q_events:
        # Fill leading rest gap
        while cursor < s_div:
            m_idx = cursor // measure_divs
            m_end = (m_idx + 1) * measure_divs
            chunk = min(s_div, m_end) - cursor
            if m_idx < n_measures:
                measures[m_idx].append(("rest", chunk, None, False, False))
            cursor += chunk
        # Fill note (with ties across barlines)
        rem = d_div
        first_chunk = True
        while rem > 0 and (cursor // measure_divs) < n_measures:
            m_idx = cursor // measure_divs
            m_end = (m_idx + 1) * measure_divs
            chunk = min(rem, m_end - cursor)
            tie_stop = not first_chunk
            tie_start = (rem > chunk)
            measures[m_idx].append(("note", chunk, ev, tie_start, tie_stop))
            cursor += chunk
            rem -= chunk
            first_chunk = False

    # Pad final measure with rests
    final_end = n_measures * measure_divs
    while cursor < final_end:
        m_idx = cursor // measure_divs
        m_end = (m_idx + 1) * measure_divs
        chunk = m_end - cursor
        measures[m_idx].append(("rest", chunk, None, False, False))
        cursor += chunk

    # Construct MusicXML DOM
    score = ET.Element("score-partwise", version="4.0")
    work = ET.SubElement(score, "work")
    ET.SubElement(work, "work-title").text = title

    part_list = ET.SubElement(score, "part-list")
    sp = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(sp, "part-name").text = "Percussion" if percussion else "Melody"

    part = ET.SubElement(score, "part", id="P1")

    for m_num, items in enumerate(measures, start=1):
        meas = ET.SubElement(part, "measure", number=str(m_num))
        if m_num == 1:
            attr = ET.SubElement(meas, "attributes")
            ET.SubElement(attr, "divisions").text = str(DIVISIONS)
            key = ET.SubElement(attr, "key")
            ET.SubElement(key, "fifths").text = "0"
            t_el = ET.SubElement(attr, "time")
            ET.SubElement(t_el, "beats").text = str(beats_num)
            ET.SubElement(t_el, "beat-type").text = str(beat_type)
            clef = ET.SubElement(attr, "clef")
            if percussion:
                ET.SubElement(clef, "sign").text = "percussion"
                ET.SubElement(clef, "line").text = "2"
            else:
                ET.SubElement(clef, "sign").text = "G"
                ET.SubElement(clef, "line").text = "2"

            # Tempo marking
            direction = ET.SubElement(meas, "direction", placement="above")
            dt = ET.SubElement(direction, "direction-type")
            metro = ET.SubElement(dt, "metronome")
            ET.SubElement(metro, "beat-unit").text = "quarter"
            ET.SubElement(metro, "per-minute").text = str(int(round(bpm)))
            ET.SubElement(direction, "sound", tempo=str(round(bpm, 1)))

        for kind, chunk_divs, ev, tie_start, tie_stop in items:
            sub_parts = _split_duration_divs(chunk_divs)
            for p_idx, sub_d in enumerate(sub_parts):
                is_first_sub = (p_idx == 0)
                is_last_sub = (p_idx == len(sub_parts) - 1)
                n_type, is_dotted = _DUR_TABLE[sub_d]

                if kind == "note" and not percussion and ev.get("chord_midis"):
                    pitches = sorted(int(m) for m in ev["chord_midis"])
                else:
                    pitches = [None] if (kind == "rest" or percussion) else [int(ev["midi"])]

                for c_idx, midi_val in enumerate(pitches):
                    n_el = ET.SubElement(meas, "note")
                    if c_idx > 0:
                        ET.SubElement(n_el, "chord")
                    if kind == "rest":
                        ET.SubElement(n_el, "rest")
                    elif percussion:
                        unp = ET.SubElement(n_el, "unpitched")
                        cls = ev.get("class", "mid")
                        disp_step, disp_oct = {"bass": ("F", 4), "mid": ("C", 5), "high": ("G", 5)}.get(cls, ("C", 5))
                        ET.SubElement(unp, "display-step").text = disp_step
                        ET.SubElement(unp, "display-octave").text = str(disp_oct)
                    else:
                        pitch = ET.SubElement(n_el, "pitch")
                        step, alter, octv = _midi_to_pitch_xml(midi_val)
                        ET.SubElement(pitch, "step").text = step
                        if alter != 0:
                            ET.SubElement(pitch, "alter").text = str(alter)
                        ET.SubElement(pitch, "octave").text = str(octv)

                    ET.SubElement(n_el, "duration").text = str(sub_d)
                    if kind == "note":
                        if (tie_stop and is_first_sub) or (not is_first_sub):
                            ET.SubElement(n_el, "tie", type="stop")
                        if (tie_start and is_last_sub) or (not is_last_sub):
                            ET.SubElement(n_el, "tie", type="start")

                    ET.SubElement(n_el, "type").text = n_type
                    if is_dotted:
                        ET.SubElement(n_el, "dot")

                    if kind == "note" and is_first_sub and c_idx == 0:
                        notations = None
                        if ev.get("accent"):
                            notations = ET.SubElement(n_el, "notations")
                            art = ET.SubElement(notations, "articulations")
                            ET.SubElement(art, "accent")
                        if ev.get("slide"):
                            if notations is None:
                                notations = ET.SubElement(n_el, "notations")
                            ET.SubElement(notations, "slide", type="start")
                        if ev.get("label"):
                            lyr = ET.SubElement(n_el, "lyric", number="1")
                            ET.SubElement(lyr, "syllabic").text = "single"
                            ET.SubElement(lyr, "text").text = str(ev["label"])

    xml_str = _prettify_xml(score)
    with open(out_xml, "w", encoding="utf-8") as f:
        f.write(xml_str)
    return out_xml


# ==============================================================================
# 4. PURE-PYTHON STANDARD MIDI FILE (.mid) WRITER (NO EXTERNAL LIBS NEEDED!)
# ==============================================================================
def _vlq(n):
    """Encode non-negative int as MIDI Variable-Length Quantity."""
    buf = [n & 0x7F]
    n >>= 7
    while n > 0:
        buf.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(buf))


def write_midi(events, bpm=100.0, percussion=False, out_mid="transcribed.mid"):
    """Write a clean Standard MIDI File (.mid) that opens in MuseScore, REAPER, or Ableton."""
    tpq = 480
    sec_per_tick = (60.0 / bpm) / tpq
    channel = 9 if percussion else 0  # MIDI channel 10 (0-indexed 9) = drums

    msgs = []
    # Tempo meta-event
    us_per_beat = int(round(60_000_000.0 / bpm))
    msgs.append((0, 0, b"\xFF\x51\x03" + us_per_beat.to_bytes(3, "big")))

    for ev in events:
        t_on = max(0, int(round(ev["start_sec"] / sec_per_tick)))
        t_off = max(t_on + 24, int(round((ev["start_sec"] + ev["dur_sec"]) / sec_per_tick)))
        vel = int(np.clip(ev.get("velocity", 90), 1, 127))
        midis = ev["chord_midis"] if (not percussion and ev.get("chord_midis")) else [ev["midi"]]
        for m in midis:
            note = int(np.clip(m, 21, 108))
            msgs.append((t_on, 1, bytes([0x90 | channel, note, vel])))
            msgs.append((t_off, 0, bytes([0x80 | channel, note, 0])))

    msgs.sort(key=lambda x: (x[0], x[1]))

    track_data = bytearray()
    last_tick = 0
    for tick, _, raw in msgs:
        delta = max(0, tick - last_tick)
        track_data.extend(_vlq(delta))
        track_data.extend(raw)
        last_tick = tick
    track_data.extend(b"\x00\xFF\x2F\x00")  # End of track

    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq)
    track_chunk = b"MTrk" + struct.pack(">I", len(track_data)) + bytes(track_data)

    with open(out_mid, "wb") as f:
        f.write(header + track_chunk)
    return out_mid


# ==============================================================================
# 5. HIGH-LEVEL ENTRYPOINTS (AUDIO -> MUSESCORE + BOLS -> MUSESCORE)
# ==============================================================================
def transcribe_to_musescore(audio_path, mode="melody", bpm=None, time_sig=(4, 4),
                            out_prefix=None, title=None):
    """
    Transcribe any audio file into MuseScore-ready .musicxml and .mid files.

    Args:
        audio_path: path to .wav (or .mp3/.ogg/.flac if ffmpeg is installed)
        mode:       "melody" | "percussion" | "polyphonic"
        bpm:        optional BPM (auto-estimated if None)
        time_sig:   tuple e.g. (4, 4), (7, 8), (15, 8)
        out_prefix: output filename prefix (defaults to audio basename)
    Returns:
        dict with paths {"musicxml": ..., "midi": ..., "bpm": ..., "event_count": ...}
    """
    base = out_prefix or os.path.splitext(os.path.basename(audio_path))[0] + "_musescore"
    score_title = title or os.path.basename(audio_path)

    if mode == "polyphonic":
        # Optional Spotify Basic-Pitch AI neural polyphonic transcription
        try:
            from basic_pitch.inference import predict_and_save
            from basic_pitch import ICASSP_2022_MODEL_PATH
        except ImportError:
            raise ImportError(
                "Polyphonic song transcription uses Spotify's open-source `basic-pitch`.\n"
                "Install it locally on Ubuntu or Google Colab with:\n"
                "    pip install basic-pitch\n"
                "Then re-run with mode='polyphonic' (it generates a multi-note MIDI you open right in MuseScore)!"
            )
        out_dir = os.path.dirname(os.path.abspath(base))
        predict_and_save([audio_path], out_dir, True, False, False, False, ICASSP_2022_MODEL_PATH)
        mid_path = os.path.join(out_dir, os.path.splitext(os.path.basename(audio_path))[0] + "_basic_pitch.mid")
        return {"musicxml": None, "midi": mid_path, "bpm": bpm, "event_count": None}

    elif mode == "percussion":
        events, est_bpm = extract_percussion_hits(audio_path, bpm=bpm)
        xml_path = write_musicxml(events, bpm=est_bpm, time_sig=time_sig,
                                  title=score_title, percussion=True, out_xml=base + ".musicxml")
        mid_path = write_midi(events, bpm=est_bpm, percussion=True, out_mid=base + ".mid")
        return {"musicxml": xml_path, "midi": mid_path, "bpm": est_bpm, "event_count": len(events)}

    else:  # "melody"
        events, est_bpm = extract_melody_notes(audio_path, bpm=bpm)
        xml_path = write_musicxml(events, bpm=est_bpm, time_sig=time_sig,
                                  title=score_title, percussion=False, out_xml=base + ".musicxml")
        mid_path = write_midi(events, bpm=est_bpm, percussion=False, out_mid=base + ".mid")
        return {"musicxml": xml_path, "midi": mid_path, "bpm": est_bpm, "event_count": len(events)}


def bols_to_musescore(bols, grouping, bpm=120, subdiv=1, title="Tabla / Konnakol Score",
                      out_prefix="tala_score"):
    """
    Convert a Hindustani Bol or Carnatic Konnakol list directly into a MuseScore .musicxml + .mid
    with the exact time signature (e.g. 15/8, 7/4, 16/4), accents on each vibhag start,
    and syllables printed right under every beat!
    """
    cycle_len = sum(grouping)
    starts = set()
    pos = 0
    for g in grouping:
        starts.add(pos * subdiv)
        pos += g

    step_sec = 60.0 / (bpm * subdiv)
    events = []
    for i, bol in enumerate(bols):
        b = bol.strip()
        if b in ("-", "", "rest"):
            continue
        low_b = b.lower()
        if low_b in ("dha", "dhi", "dhin", "ge", "ghe", "thom", "tha", "dhim"):
            cls, midi = "bass", 36
        elif low_b in ("na", "ta", "tin", "tu", "tun", "nam", "cha", "pu"):
            cls, midi = "mid", 45
        else:
            cls, midi = "high", 42
        slot_in_cycle = i % (cycle_len * subdiv)
        events.append({
            "midi": midi,
            "start_sec": i * step_sec,
            "dur_sec": step_sec * 0.9,
            "velocity": 115 if slot_in_cycle in starts else 78,
            "accent": slot_in_cycle in starts,
            "class": cls,
            "label": b,
        })

    # Choose denominator so each beat maps cleanly (subdiv=1 -> /4, subdiv=2 -> /8)
    beat_type = 4 if subdiv == 1 else 8
    beats_num = cycle_len * (1 if subdiv == 1 else 2)
    xml_path = write_musicxml(events, bpm=bpm, time_sig=(beats_num, beat_type),
                              title=title, percussion=True, out_xml=out_prefix + ".musicxml")
    mid_path = write_midi(events, bpm=bpm, percussion=True, out_mid=out_prefix + ".mid")
    return {"musicxml": xml_path, "midi": mid_path, "bpm": bpm, "event_count": len(events)}


def _parse_time_sig(s):
    a, b = s.split("/")
    return (int(a), int(b))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Transcribe audio into MuseScore (.musicxml & .mid)")
    parser.add_argument("audio", help="Input audio file (.wav, or .mp3/.ogg/.flac via ffmpeg)")
    parser.add_argument("--mode", choices=["melody", "percussion", "polyphonic"], default="melody")
    parser.add_argument("--bpm", type=float, default=None, help="Known tempo in BPM (auto-detected if omitted)")
    parser.add_argument("--time-sig", default="4/4", help="Time signature, e.g. 4/4, 7/8, 15/8")
    parser.add_argument("--out", default=None, help="Output file prefix")
    args = parser.parse_args()

    res = transcribe_to_musescore(
        args.audio, mode=args.mode, bpm=args.bpm,
        time_sig=_parse_time_sig(args.time_sig), out_prefix=args.out
    )
    print("Transcription complete:", res)
