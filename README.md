# Indian Music Lab — Raga & Tala Improviser

An interactive, 100% browser-based studio for exploring and improvising **Hindustani (North Indian)** and **Carnatic (South Indian)** ragas and talas on guitar and sitar.

- **Try online:** `https://plaskar.github.io/indian_music_lab/`
- **20 Ragas & 20 Talas:** 10 Hindustani + 10 Carnatic ragas and talas, with Shakti-inspired chords, closing tihais/korvais, and English / हिन्दी / বাংলা UI.
- **Real Audio in Browser:** Bundled MuseScore General SF3 SoundFonts (Nylon, Steel, Jazz Guitar & Sitar via SpessaSynth), real acoustic tabla & tanpura samples, and custom `.sf2`/`.sf3` support.
- **Notation & Export:** Live synced Swar & Western note flow, 6-string guitar tablature, cycle text grid, and instant **WAV**, **MIDI (`.mid`)**, and **MuseScore (`.musicxml`)** download.

## Run Locally

Opening `main.html` directly via `file://` will not load the local SoundFonts/audio samples or `AudioWorklet` because of browser security restrictions. Serve the repository folder with any static HTTP server instead:

```bash
git clone https://github.com/plaskar/indian_music_lab.git
cd indian_music_lab
python3 -m http.server 8081 --bind 127.0.0.1
```

Then open **`http://127.0.0.1:8081/`** in your browser (or use any static server such as VS Code Live Server or `npx serve`).

## Repository Layout

- `index.html`, `main.html`, `website/` — Client-side Web Studio (JS composer, SpessaSynth SoundFont player, bundled SF3 instruments, acoustic tabla & tanpura samples).
- `code/` — Reference Python modules for Hindustani/Carnatic raga & tala definitions, guitar tablature, Shakti chords, and audio-to-MuseScore transcription.
- `notes/improvisation_logic.pdf` — Concise explanation of the raga/tala improvisation, energy arc, and Shakti chord algorithm.
