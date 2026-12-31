# Indian Classical Music & Audio-to-MuseScore Python Lab

A modular, hands-on Python toolkit for exploring **Hindustani & Carnatic Talas and Ragas**, composing with bols/konnakol and microtonal ornaments, and transcribing recorded audio directly into **MuseScore** (`.musicxml` & `.mid`).

## What's Inside

| File | Description |
| --- | --- |
| `code/hindustani_talas.py` | 10 Hindustani Talas (Teental, Jhaptal, Rupak, Ektaal, Dadra, Keherwa, Deepchandi, Dhamar, Ada Chautaal, Pancham Sawari) with Gharana timbre profiles (Delhi, Punjab, Benares, Lucknow, Farrukhabad), tabla + tanpura synth, and `SAMPLE_DIR` hook for real tabla WAV hits. |
| `code/carnatic_talas.py` | 10 Carnatic Talas (Adi, Rupaka, Misra Chapu, Khanda Chapu, Tisra Eka, Khanda Ata, Sankirna Chapu, Misra Jhampa, Tisra Triputa, Chatusra Dhruva) with Konnakol/Solkattu, Nadai/Gati switching, Korvai builder, and Mridangam + Tambura synth. |
| `code/hindustani_ragas.py` | 10 Hindustani Ragas (Yaman, Bhairav, Bhupali, Malkauns, Darbari Kanada, Bhimpalasi, Bageshri, Desh, Marwa, Bhairavi) with selectable root `Sa` (`"C#4"`, `"D3"`, Hz), 22-shruti ratios, Arohana/Avarohana, and continuous-pitch **Meend, Andolan, Kan-Swar & Murki** ornaments. |
| `code/carnatic_ragas.py` | 10 Carnatic Ragas (Mayamalavagowla, Kalyani, Shankarabharanam, Mohanam, Hamsadhwani, Kharaharapriya, Todi, Kambhoji, Charukesi, Abheri) with selectable `Sa` or Carnatic **Kattai** (`"1.5 kattai"`, `"2 kattai"`), 16-swarasthana ratios, and **Kampita, Jaru, Nokku, Sphurita & Odukkal** gamakas. |
| `code/audio_to_musescore.py` | Transcribe recorded melodies (`--mode melody`), percussion (`--mode percussion`), or full polyphonic songs (`--mode polyphonic` via Spotify `basic-pitch`) into `.musicxml` and `.mid` files that open directly in **MuseScore**. Also includes `bols_to_musescore()` to turn any bol/konnakol pattern into readable sheet music! |
| `code/improvised_raga.py` | Composes an improvised guitar piece in a Hindustani raga (default: Yaman): scale up and down, improvised tala cycles with accented rhythms, and a closing tihai. Writes `.wav`, `.musicxml` and `.mid` into `output/`. |
| `code/carnatic_improv.py` | Composes an improvised guitar piece in a Carnatic raga and tala with Shakti-inspired chords and closing korvai. |
| `index.html`, `main.html`, `website/` | 100% client-side interactive Web Studio (no server required) with browser raga/tala improvisation, SpessaSynth SF3 guitar/sitar, acoustic tabla & tanpura, guitar tablature, and WAV/MIDI/MusicXML export. |

## Quick Start — Web Studio (Client-Side)

Serve the repo root over any static HTTP server (needed for Web Audio `AudioWorklet`):

```bash
python3 -m http.server 8081 --bind 127.0.0.1
# Open http://127.0.0.1:8081/
```

## Quick Start — Python Toolkit (Ubuntu / Linux)

```bash
pip install numpy scipy

# Transcribe an audio recording from the terminal:
python3 code/audio_to_musescore.py my_guitar_riff.wav --mode melody --bpm 110 --time-sig 4/4
python3 code/audio_to_musescore.py my_tabla_take.wav --mode percussion --bpm 136 --time-sig 7/8
```

### Improvise a Raga on Guitar

```bash
python3 code/improvised_raga.py                                  # Yaman, 6 cycles, 90 bpm
python3 code/improvised_raga.py --cycles 8 --bpm 110 --density 0.8 --seed random
```

### Optional Upgrades (MP3 Export & Full Polyphonic Songs)

```bash
# 1. Enable MP3 input/output (wav <-> mp3):
sudo apt install ffmpeg

# 2. Enable AI polyphonic song transcription (chords, guitar+vocals, full mixes):
pip install basic-pitch
python3 code/audio_to_musescore.py favorite_song.mp3 --mode polyphonic
```
