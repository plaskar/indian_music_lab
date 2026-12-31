# Indian Music Lab

A Python toolkit for learning Hindustani and Carnatic talas and ragas. It synthesizes them to audio with numpy/scipy, and transcribes audio or bol patterns into files that open in MuseScore (`.musicxml` and `.mid`). The student-facing entry point is the walkthrough notebook. See `README.md` for install steps and the full list of talas and ragas.

## Layout

| File | Role | Main functions |
| --- | --- | --- |
| `code/hindustani_talas.py` (`ht`) | 10 talas, 5 gharana timbre profiles, tabla + tanpura synth | `render_tala`, `render_bol_sequence` |
| `code/carnatic_talas.py` (`ct`) | 10 talas, konnakol, nadai switching, mridangam + tambura synth | `render_tala`, `render_konnakol_sequence`, `build_korvai` |
| `code/hindustani_ragas.py` (`hr`) | 10 ragas, 22-shruti ratios, meend/andolan/kan/murki | `render_raga_showcase`, `parse_root_hz` |
| `code/carnatic_ragas.py` (`cr`) | 10 ragas, 16 swarasthanas, kattai roots, gamakas | `render_raga_showcase`, `parse_shruti_hz` |
| `code/audio_to_musescore.py` (`a2m`) | Audio or bols to MusicXML + MIDI; also a CLI | `transcribe_to_musescore`, `bols_to_musescore` |
| `code/improvised_raga.py` (`ir`) | Rule-based raga improvisation on synthesized guitar (Yaman by default); also a CLI | `improvise_raga`, `generate_improvisation`, `notes_to_text` |
| `indian_music_student_walkthrough.ipynb` | Lessons 1-6, imports the five modules above except `improvised_raga` | |
| `code/strip_notebook_outputs.py` | Git filter, see below | |
| `output/music/`, `output/musescore/` | Generated audio / generated scores (git-ignored) | |

All code goes in `code/`; keep the project root clean. The folder is put on `sys.path` (the notebook's setup cell does this) and modules are imported by plain name. Don't add an `__init__.py` or `import code`: that name belongs to a standard library module.

The tala, raga and transcription modules do not import each other; `improvised_raga.py` builds on `hr`, `ht` and `a2m`. Small DSP helpers (`_lowpass`, tanpura, note parsing) are duplicated in each, so a fix in one may be needed in its sibling. Each tala and raga module also has `list_*()` and `describe_*()`, and keeps its musical data in one top-level dict (e.g. `HINDUSTANI_TALAS`).

## Output paths

- The library functions write exactly where they are told: `out_file` is a full path, `out_prefix` is a path without extension. They do not create folders. If omitted, files go to the current directory; this also applies to the `audio_to_musescore.py` CLI without `--out`. `improvised_raga.improvise_raga` and its CLI are the exception: they default to `output/` and create it.
- The notebook's setup cell creates both output folders and defines `music_path("x.wav")` and `score_path("x")`. Use these for anything new in the notebook, so nothing lands in the project root.
- Paths are relative to the notebook's folder, which also keeps it working in Google Colab.

## Good to know

- Tala data: the bol list length must equal beats x `subdiv`, and `"-"` is a rest. `gharana_variants` override `theka`; an unlisted gharana falls back to `theka`.
- Swar suffixes: `.` is the lower octave, `'` the upper. Hindustani case matters (`r` komal, `R` shuddha; `m` shuddha, `M` tivra).
- MusicXML output is quantized to a 16th-note grid (`DIVISIONS = 4`) in 12-tone pitch, so microtones and ornaments are lost in scores.
- `mode="melody"` expects a solo line: render with `add_drone=False` before transcribing.
- `mode="polyphonic"` needs the optional `basic-pitch` package. It writes only MIDI, named `<audio>_basic_pitch.mid`, and uses just the folder part of `out_prefix`.
- MP3 input and export need `ffmpeg`. Without it, `export_mp3=True` silently returns the WAV.

## Git

- Generated audio and scores are ignored on purpose (`.gitignore`), to keep the repo small. Use `git add -f` for a deliberate exception.
- `.gitattributes` runs notebooks through `code/strip_notebook_outputs.py`, so git stores them without outputs while the working copy keeps them. The filter needs three `git config` commands per clone, listed in that script. Checking out or restoring the notebook from git therefore gives a copy without outputs.

## Working on the notebook

- It is about 29 MB because the audio players are embedded in cell outputs. Don't read it whole; extract the cell sources with a short Python script.
- To edit by script, save with `json.dumps(nb, indent=1, ensure_ascii=False) + "\n"`, which matches the existing formatting exactly.
- There is no test suite. To check a change, run the code cells in a copy of the project (including `code/`) outside this folder, so the files in `output/` are not overwritten.

## Web Studio (`main.html` & `website/`)

- **JS-first workflow (important):** Make web app changes to the **client-side JS version only** (`main.html`, `website/app.js`, `website/composer_js.js`, `website/catalog_data.js`, `website/spessa_player.js`, `website/i18n.js`, `website/style.css`).
- **Python backend sync caveat:** The optional Python server (`website/server.py`, `website/carnatic_improv.py`, and `code/*.py`) is **not** automatically kept in sync with JS-only changes. If we later decide to use or rely on the Python server mode, any changes made to the JS version will need to be replicated into the Python version.
- **Serving locally / over SSH:** Because `spessa_player.js` uses Web Audio `AudioWorklet` (which requires a secure context like `http://localhost`, not `file://` or a plain LAN IP), serve the repo root over HTTP (e.g. `python3 -m http.server 8081 --bind 127.0.0.1` for JS-only, or `python3 website/server.py --port 8081` for Python backend) and forward that port over SSH if accessing from another machine.
