/*
 * website/spessa_player.js — Client-Side SpessaSynth v4 (SF2/SF3) + Tanpura Drone Engine
 * =======================================================================================
 * Plays generated MIDI directly in the browser using real open-source SoundFonts
 * (MuseScore General split SF3, GeneralUser GS, Full MuseScore General, or any local
 * .sf2/.sf3 file dropped by the user), paired with a Web Audio Tanpura/Tambura drone.
 *
 * Automatically falls back to a built-in Web Audio plucked-guitar synth if offline
 * or if a remote SoundFont cannot be reached.
 */
(function (root) {
  "use strict";

  const SPESSA_MODULE_URLS = [
    "https://esm.sh/spessasynth_lib@4",
    "https://cdn.jsdelivr.net/npm/spessasynth_lib@4/dist/index.js",
  ];
  const SPESSA_WORKLET_URLS = [
    "https://cdn.jsdelivr.net/npm/spessasynth_lib@4/dist/spessasynth_processor.min.js",
    "https://unpkg.com/spessasynth_lib@4/dist/spessasynth_processor.min.js",
  ];

  const SOUNDFONT_PRESETS = {
    musescore_split: {
      label: "MuseScore General — Guitar Pack (MIT, fast ~2 MB)",
      type: "split_gm",
      indexUrls: [
        "https://cdn.jsdelivr.net/gh/hikashop-nicolas/scoredit-sounds@master/gm/index.json",
        "https://cdn.jsdelivr.net/gh/hikashop-nicolas/scoredit-sounds@main/gm/index.json",
      ],
    },
    generaluser: {
      label: "GeneralUser GS (Full GM, ~30 MB)",
      type: "single",
      url: "https://cdn.jsdelivr.net/gh/mrbumpy409/GeneralUser-GS@main/GeneralUser-GS.sf2",
    },
    musescore_full: {
      label: "MuseScore General Full (.sf3, MIT, ~35 MB)",
      type: "single",
      url: "https://raw.githubusercontent.com/wrightflyer/SF2_SoundFonts/master/MuseScore_General.sf3",
    },
    builtin: {
      label: "Built-in Offline Web Audio Guitar (0 MB)",
      type: "builtin",
    },
  };

  // ============================================================================
  // WEB AUDIO TANPURA / TAMBURA DRONE (continuous jawari-rich 4-string cycle)
  // ============================================================================
  class TanpuraDrone {
    constructor(audioCtx) {
      this.ctx = audioCtx;
      this.master = audioCtx.createGain();
      this.master.gain.value = 0.0;
      this.master.connect(audioCtx.destination);
      this.running = false;
      this.timer = null;
      this.stepIdx = 0;
      this.saHz = 146.83;
      this.hasPa = true;
    }

    configure(saHz, hasPa) {
      // Keep tanpura in warm vocal/cello register (around 130..240 Hz)
      this.saHz = saHz < 125 ? saHz * 2 : (saHz > 260 ? saHz * 0.5 : saHz);
      this.hasPa = Boolean(hasPa);
    }

    start() {
      if (this.running) return;
      this.running = true;
      this.stepIdx = 0;
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now);
      this.master.gain.setValueAtTime(this.master.gain.value, now);
      this.master.gain.linearRampToValueAtTime(0.11, now + 0.6);
      this._pluckNext();
      this.timer = setInterval(() => this._pluckNext(), 1150);
    }

    stop() {
      this.running = false;
      if (this.timer) { clearInterval(this.timer); this.timer = null; }
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now);
      this.master.gain.setValueAtTime(this.master.gain.value, now);
      this.master.gain.linearRampToValueAtTime(0.0, now + 0.25);
    }

    _pluckNext() {
      if (!this.running || this.ctx.state !== "running") return;
      const ratios = [this.hasPa ? 0.75 : (2 / 3), 1.0, 1.0018, 0.5]; // Pa/Ma, Sa, Sa (slight shimmer), mandra Sa
      const freq = this.saHz * ratios[this.stepIdx % 4];
      this.stepIdx++;

      const now = this.ctx.currentTime;
      const dur = 4.6;
      const osc = this.ctx.createOscillator();
      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(freq, now);

      // Jawari bridge resonance: bandpass sweep + warm lowpass
      const bp = this.ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(freq * 4.2, now);
      bp.frequency.exponentialRampToValueAtTime(freq * 2.1, now + dur);
      bp.Q.value = 1.6;

      const lp = this.ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.setValueAtTime(1600, now);

      const env = this.ctx.createGain();
      env.gain.setValueAtTime(0.0001, now);
      env.gain.linearRampToValueAtTime(0.28, now + 0.22);
      env.gain.exponentialRampToValueAtTime(0.001, now + dur);

      osc.connect(bp);
      bp.connect(lp);
      lp.connect(env);
      env.connect(this.master);

      osc.start(now);
      osc.stop(now + dur + 0.05);
    }
  }

  // ============================================================================
  // BUILT-IN OFFLINE WEB AUDIO ACOUSTIC PLUCK FALLBACK
  // ============================================================================
  function createKarplusNoteBuffer(ctx, freq, durSec, velocity, slideFromHz) {
    const sr = ctx.sampleRate;
    const release = Math.floor(0.06 * sr);
    const n = Math.max(64, Math.floor(durSec * sr) + release);
    const buf = ctx.createBuffer(1, n, sr);
    const out = buf.getChannelData(0);
    const force = Math.max(0.15, Math.min(1.0, velocity / 127.0));

    const period = Math.max(4, sr / Math.max(55, freq));
    const delayLen = Math.floor(period);
    const delay = new Float32Array(delayLen);
    // Warm nylon-like pluck excitation
    let prev = 0;
    const alpha = 0.22 + 0.55 * force * force;
    for (let i = 0; i < delayLen; i++) {
      const w = (Math.random() * 2 - 1);
      prev = prev + alpha * (w - prev);
      delay[i] = prev;
    }
    const decay = Math.pow(10, -2.6 / (3.8 * Math.max(60, freq)));
    let idx = 0;
    for (let i = 0; i < n; i++) {
      const nextIdx = (idx + 1) % delayLen;
      const sample = delay[idx];
      out[i] = sample;
      delay[idx] = decay * 0.5 * (sample + delay[nextIdx]);
      idx = nextIdx;
    }
    if (slideFromHz && slideFromHz > 0) {
      const glide = Math.min(Math.floor(0.15 * sr), Math.floor(n / 2));
      const copy = out.slice();
      let pos = 0;
      for (let i = 0; i < n; i++) {
        let rate = 1.0;
        if (i < glide) {
          const s = 0.5 * (1 - Math.cos(Math.PI * (i / glide)));
          rate = Math.pow(slideFromHz / freq, 1 - s);
        }
        const i0 = Math.floor(pos);
        const frac = pos - i0;
        out[i] = i0 + 1 < n ? copy[i0] * (1 - frac) + copy[i0 + 1] * frac : 0;
        pos += rate;
      }
    }
    for (let i = 0; i < release; i++) {
      const g = 0.5 * (1 + Math.cos(Math.PI * (i / release)));
      out[n - release + i] *= g;
    }
    let rms = 0;
    const probe = Math.min(n, Math.floor(0.08 * sr));
    for (let i = 0; i < probe; i++) rms += out[i] * out[i];
    rms = Math.sqrt(rms / Math.max(1, probe)) + 1e-9;
    const gain = (0.22 * force * force) / rms;
    for (let i = 0; i < n; i++) out[i] = Math.tanh(out[i] * gain);
    return buf;
  }

  // ============================================================================
  // SPESSASYNTH CLIENT PLAYER CONTROLLER
  // ============================================================================
  class SpessaClientPlayer {
    constructor(callbacks = {}) {
      this.onStatus = callbacks.onStatus || (() => {});
      this.onTimeUpdate = callbacks.onTimeUpdate || (() => {});
      this.onEnded = callbacks.onEnded || (() => {});

      this.ctx = null;
      this.drone = null;
      this.spessaLib = null;
      this.synth = null;
      this.sequencer = null;
      this.workletLoaded = false;

      this.presetKey = "musescore_split";
      this.program = 24; // GM 24 Classical Nylon Guitar
      this.includeDrone = true;
      this.sfCache = new Map(); // cacheKey -> ArrayBuffer
      this.splitIndexCache = null;
      this.loadedSfKey = null;
      this.localSfBuffer = null;
      this.localSfName = null;

      this.piece = null;
      this.midiBytes = null;
      this.useBuiltin = false;
      this.isPlaying = false;
      this.rafId = null;

      // Fallback Web Audio playback state
      this.fbStartCtxTime = 0;
      this.fbOffsetSec = 0;
      this.fbNodes = [];
      this.fbEndTimer = null;
    }

    async _ensureAudioContext() {
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        this.ctx = new AudioCtx();
        this.drone = new TanpuraDrone(this.ctx);
      }
      if (this.ctx.state === "suspended") {
        await this.ctx.resume();
      }
      return this.ctx;
    }

    async _initSpessa() {
      await this._ensureAudioContext();
      if (this.synth && this.sequencer) return true;

      this.onStatus("Loading SpessaSynth engine...", "loading");
      let lib = null;
      for (const url of SPESSA_MODULE_URLS) {
        try {
          lib = await import(url);
          if (lib && lib.WorkletSynthesizer && lib.Sequencer) break;
        } catch (e) {
          console.warn("[SpessaPlayer] Module CDN failed:", url, e);
        }
      }
      if (!lib || !lib.WorkletSynthesizer) {
        throw new Error("Could not load spessasynth_lib from CDN.");
      }
      this.spessaLib = lib;

      if (!this.workletLoaded) {
        let loaded = false;
        for (const wUrl of SPESSA_WORKLET_URLS) {
          try {
            const resp = await fetch(wUrl);
            if (!resp.ok) continue;
            const code = await resp.text();
            const blobUrl = URL.createObjectURL(new Blob([code], { type: "application/javascript" }));
            await this.ctx.audioWorklet.addModule(blobUrl);
            URL.revokeObjectURL(blobUrl);
            loaded = true;
            break;
          } catch (e) {
            console.warn("[SpessaPlayer] Worklet CDN failed:", wUrl, e);
          }
        }
        if (!loaded) throw new Error("Could not load SpessaSynth AudioWorklet processor.");
        this.workletLoaded = true;
      }

      this.synth = new lib.WorkletSynthesizer(this.ctx);
      this.synth.connect(this.ctx.destination);
      this.sequencer = new lib.Sequencer(this.synth);
      this.sequencer.loopCount = 0;
      return true;
    }

    async _fetchSplitGuitarSf(program) {
      if (!this.splitIndexCache) {
        let baseUrl = null, idxData = null;
        for (const url of SOUNDFONT_PRESETS.musescore_split.indexUrls) {
          try {
            const res = await fetch(url);
            if (res.ok) {
              idxData = await res.json();
              baseUrl = url.replace(/index\.json$/, "");
              break;
            }
          } catch {}
        }
        if (!idxData) throw new Error("Could not fetch MuseScore split instrument index.");
        this.splitIndexCache = { baseUrl, data: idxData };
      }

      const { baseUrl, data } = this.splitIndexCache;
      // Find matching program entry in index.json (supports array or object schemas)
      let file = null;
      if (Array.isArray(data)) {
        const entry = data.find((x) => Number(x.program ?? x.id ?? x.midi) === Number(program));
        file = entry && (entry.file || entry.filename || entry.path);
      } else if (data && typeof data === "object") {
        const list = data.instruments || data.programs || data.files || data;
        if (Array.isArray(list)) {
          const entry = list.find((x) => Number(x.program ?? x.id ?? x.midi) === Number(program));
          file = entry && (entry.file || entry.filename || entry.path);
        } else if (list[String(program)]) {
          const entry = list[String(program)];
          file = typeof entry === "string" ? entry : (entry.file || entry.filename || entry.path);
        }
      }
      if (!file) throw new Error(`Program ${program} not found in split MuseScore SoundFont index.`);
      const sfUrl = baseUrl + file.replace(/^\/+/, "");
      const res = await fetch(sfUrl);
      if (!res.ok) throw new Error(`Failed to fetch ${sfUrl} (${res.status})`);
      return await res.arrayBuffer();
    }

    async ensureSoundFont(presetKey = this.presetKey, program = this.program) {
      this.presetKey = presetKey;
      this.program = Number(program);

      if (presetKey === "builtin") {
        this.useBuiltin = true;
        this.onStatus("Ready · Built-in Offline Web Audio Guitar", "ok");
        return true;
      }

      try {
        await this._initSpessa();

        let cacheKey = presetKey === "musescore_split" ? `split_${this.program}` : presetKey;
        let buffer = null;

        if (presetKey === "local") {
          if (!this.localSfBuffer) {
            this.onStatus("Select a local .sf2 or .sf3 SoundFont file", "warn");
            this.useBuiltin = true;
            return false;
          }
          cacheKey = `local_${this.localSfName}`;
          buffer = this.localSfBuffer;
        } else if (this.sfCache.has(cacheKey)) {
          buffer = this.sfCache.get(cacheKey);
        } else if (presetKey === "musescore_split") {
          this.onStatus("Downloading MuseScore guitar SoundFont (~2 MB)...", "loading");
          try {
            buffer = await this._fetchSplitGuitarSf(this.program);
          } catch (splitErr) {
            console.warn("[SpessaPlayer] Split SF failed, falling back to GeneralUser GS:", splitErr);
            this.onStatus("Downloading GeneralUser GS SoundFont (~30 MB)...", "loading");
            const r = await fetch(SOUNDFONT_PRESETS.generaluser.url);
            if (!r.ok) throw new Error(`GeneralUser GS fetch failed (${r.status})`);
            buffer = await r.arrayBuffer();
            cacheKey = "generaluser";
          }
          this.sfCache.set(cacheKey, buffer);
        } else {
          const preset = SOUNDFONT_PRESETS[presetKey];
          this.onStatus(`Downloading ${preset.label}...`, "loading");
          const res = await fetch(preset.url);
          if (!res.ok) throw new Error(`SoundFont download failed (${res.status})`);
          buffer = await res.arrayBuffer();
          this.sfCache.set(cacheKey, buffer);
        }

        if (this.loadedSfKey !== cacheKey) {
          this.onStatus("Loading SoundFont into SpessaSynth...", "loading");
          // Pass a fresh slice so SpessaSynth transferables never detach our cached ArrayBuffer
          const copy = buffer.slice(0);
          if (this.loadedSfKey && this.synth.soundBankManager.deleteSoundBank) {
            try { await this.synth.soundBankManager.deleteSoundBank("main"); } catch {}
          }
          await this.synth.soundBankManager.addSoundBank(copy, "main");
          await this.synth.isReady;
          this.loadedSfKey = cacheKey;
        }

        this.useBuiltin = false;
        const label = presetKey === "local"
          ? `SpessaSynth · ${this.localSfName}`
          : `SpessaSynth · ${SOUNDFONT_PRESETS[presetKey]?.label || cacheKey}`;
        this.onStatus(label, "ok");
        return true;
      } catch (err) {
        console.warn("[SpessaPlayer] Falling back to built-in offline synth:", err);
        this.useBuiltin = true;
        this.onStatus("Offline fallback · Built-in Web Audio Guitar (load local .sf2/.sf3 for sampled sound)", "warn");
        return false;
      }
    }

    async loadLocalSoundFont(file) {
      this.onStatus(`Reading ${file.name}...`, "loading");
      this.localSfBuffer = await file.arrayBuffer();
      this.localSfName = file.name;
      this.presetKey = "local";
      this.loadedSfKey = null;
      await this.ensureSoundFont("local", this.program);
      if (this.piece) {
        await this.loadPiece(this.piece, { program: this.program, drone: this.includeDrone, autoPlay: false });
      }
    }

    async loadPiece(piece, opts = {}) {
      this.stop();
      this.piece = piece;
      this.program = Number(opts.program ?? this.program);
      this.includeDrone = opts.drone !== undefined ? Boolean(opts.drone) : this.includeDrone;

      this.midiBytes = root.IMLComposer.writeMidiBytes(piece.events, {
        bpm: piece.bpm,
        program: this.program,
        playbackStrum: true,
      });

      if (this.drone) {
        this.drone.configure(piece.sa_hz, piece.has_pa);
      }

      if (!this.useBuiltin && this.sequencer && this.loadedSfKey) {
        this.sequencer.loadNewSongList([{
          binary: this.midiBytes.buffer.slice(0),
          fileName: `${piece.raga}_${piece.tala}.mid`,
        }]);
        this.sequencer.pause();
        this.sequencer.currentTime = 0;
      }
      this.fbOffsetSec = 0;
      this.onTimeUpdate(0, piece.duration_sec, false);
    }

    async play() {
      if (!this.piece) return;
      await this._ensureAudioContext();
      this.drone.configure(this.piece.sa_hz, this.piece.has_pa);

      if (this.presetKey !== "builtin" && !this.loadedSfKey) {
        await this.ensureSoundFont(this.presetKey, this.program);
      }

      if (!this.useBuiltin && this.sequencer) {
        // Load MIDI if not yet loaded into sequencer
        if (!this.sequencer.midiData || this.fbOffsetSec === 0) {
          this.sequencer.loadNewSongList([{
            binary: this.midiBytes.buffer.slice(0),
            fileName: `${this.piece.raga}_${this.piece.tala}.mid`,
          }]);
          if (this.fbOffsetSec > 0) this.sequencer.currentTime = this.fbOffsetSec;
        }
        this.sequencer.play();
        this.isPlaying = true;
        if (this.includeDrone) this.drone.start();
        this._startTicker();
      } else {
        this._playBuiltin(this.fbOffsetSec);
      }
    }

    pause() {
      if (!this.isPlaying) return;
      this.isPlaying = false;
      this._stopTicker();
      if (this.drone) this.drone.stop();

      if (!this.useBuiltin && this.sequencer) {
        this.fbOffsetSec = this.sequencer.currentTime || 0;
        this.sequencer.pause();
      } else {
        this.fbOffsetSec = Math.max(0, this.ctx.currentTime - this.fbStartCtxTime);
        this._stopBuiltinNodes();
      }
      this.onTimeUpdate(this.fbOffsetSec, this.piece ? this.piece.duration_sec : 0, false);
    }

    stop() {
      this.isPlaying = false;
      this._stopTicker();
      if (this.drone) this.drone.stop();
      if (this.sequencer) {
        try {
          this.sequencer.pause();
          this.sequencer.currentTime = 0;
        } catch {}
      }
      this._stopBuiltinNodes();
      this.fbOffsetSec = 0;
      if (this.piece) this.onTimeUpdate(0, this.piece.duration_sec, false);
    }

    async seek(sec) {
      if (!this.piece) return;
      const target = Math.max(0, Math.min(this.piece.duration_sec, Number(sec)));
      this.fbOffsetSec = target;
      const wasPlaying = this.isPlaying;

      if (!this.useBuiltin && this.sequencer) {
        if (!this.sequencer.midiData) {
          this.sequencer.loadNewSongList([{
            binary: this.midiBytes.buffer.slice(0),
            fileName: `${this.piece.raga}_${this.piece.tala}.mid`,
          }]);
        }
        this.sequencer.currentTime = target;
        if (!wasPlaying) await this.play();
      } else {
        this._stopBuiltinNodes();
        if (wasPlaying) {
          this._playBuiltin(target);
        } else {
          await this.play();
        }
      }
    }

    _playBuiltin(offsetSec) {
      this._stopBuiltinNodes();
      const ctx = this.ctx;
      this.fbStartCtxTime = ctx.currentTime - offsetSec;
      this.isPlaying = true;
      if (this.includeDrone) this.drone.start();

      const now = ctx.currentTime;
      for (const ev of this.piece.events) {
        if (ev.start_sec + ev.dur_sec < offsetSec) continue;
        const when = now + Math.max(0, ev.start_sec - offsetSec);
        if (ev.chord_freqs && ev.chord_freqs.length) {
          const ordered = ev.strum === "up" ? ev.chord_freqs.slice().reverse() : ev.chord_freqs.slice();
          const spread = ({ roll: 0.028, down: 0.014, up: 0.011 }[ev.strum] || 0.014);
          const gainScale = 0.68 / Math.sqrt(ordered.length);
          ordered.forEach((f, k) => {
            const buf = createKarplusNoteBuffer(ctx, f, Math.max(0.22, ev.dur_sec), ev.velocity || 85, null);
            const src = ctx.createBufferSource();
            src.buffer = buf;
            const g = ctx.createGain();
            g.gain.value = gainScale;
            src.connect(g);
            g.connect(ctx.destination);
            src.start(when + k * spread);
            this.fbNodes.push(src);
          });
        } else {
          const buf = createKarplusNoteBuffer(ctx, ev.freq, Math.max(0.14, ev.dur_sec), ev.velocity || 85, ev.slide_from_hz);
          const src = ctx.createBufferSource();
          src.buffer = buf;
          src.connect(ctx.destination);
          src.start(when);
          this.fbNodes.push(src);
        }
      }
      const remMs = Math.max(100, (this.piece.duration_sec - offsetSec + 0.6) * 1000);
      this.fbEndTimer = setTimeout(() => {
        if (this.isPlaying) {
          this.stop();
          this.onEnded();
        }
      }, remMs);
      this._startTicker();
    }

    _stopBuiltinNodes() {
      if (this.fbEndTimer) { clearTimeout(this.fbEndTimer); this.fbEndTimer = null; }
      for (const n of this.fbNodes) {
        try { n.stop(); } catch {}
      }
      this.fbNodes = [];
    }

    _startTicker() {
      this._stopTicker();
      const tick = () => {
        if (!this.isPlaying || !this.piece) return;
        const dur = this.piece.duration_sec;
        let cur = 0;
        if (!this.useBuiltin && this.sequencer) {
          cur = this.sequencer.currentTime || 0;
          if (!this.sequencer.isPlaying && cur >= dur - 0.15) {
            this.stop();
            this.onEnded();
            return;
          }
        } else {
          cur = Math.max(0, this.ctx.currentTime - this.fbStartCtxTime);
        }
        this.onTimeUpdate(Math.min(cur, dur), dur, true);
        this.rafId = requestAnimationFrame(tick);
      };
      this.rafId = requestAnimationFrame(tick);
    }

    _stopTicker() {
      if (this.rafId) { cancelAnimationFrame(this.rafId); this.rafId = null; }
    }

    // ==========================================================================
    // CLIENT-SIDE OFFLINE WAV EXPORT (44.1 kHz 16-bit PCM)
    // ==========================================================================
    async exportWavBlob() {
      if (!this.piece) return null;
      const sr = 44100;
      const dur = this.piece.duration_sec + 1.8;
      const offline = new OfflineAudioContext(1, Math.ceil(dur * sr), sr);

      for (const ev of this.piece.events) {
        if (ev.chord_freqs && ev.chord_freqs.length) {
          const ordered = ev.strum === "up" ? ev.chord_freqs.slice().reverse() : ev.chord_freqs.slice();
          const spread = ({ roll: 0.028, down: 0.014, up: 0.011 }[ev.strum] || 0.014);
          const gainScale = 0.68 / Math.sqrt(ordered.length);
          ordered.forEach((f, k) => {
            const buf = createKarplusNoteBuffer(offline, f, Math.max(0.22, ev.dur_sec), ev.velocity || 85, null);
            const src = offline.createBufferSource();
            src.buffer = buf;
            const g = offline.createGain();
            g.gain.value = gainScale;
            src.connect(g);
            g.connect(offline.destination);
            src.start(ev.start_sec + k * spread);
          });
        } else {
          const buf = createKarplusNoteBuffer(offline, ev.freq, Math.max(0.14, ev.dur_sec), ev.velocity || 85, ev.slide_from_hz);
          const src = offline.createBufferSource();
          src.buffer = buf;
          src.connect(offline.destination);
          src.start(ev.start_sec);
        }
      }

      if (this.includeDrone) {
        const saHz = this.piece.sa_hz < 125 ? this.piece.sa_hz * 2 : (this.piece.sa_hz > 260 ? this.piece.sa_hz * 0.5 : this.piece.sa_hz);
        const ratios = [this.piece.has_pa ? 0.75 : (2 / 3), 1.0, 1.0018, 0.5];
        const droneGain = offline.createGain();
        droneGain.gain.value = 0.09;
        droneGain.connect(offline.destination);
        let step = 0;
        for (let t = 0; t < dur - 1.5; t += 1.15) {
          const freq = saHz * ratios[step++ % 4];
          const osc = offline.createOscillator();
          osc.type = "sawtooth";
          osc.frequency.setValueAtTime(freq, t);
          const bp = offline.createBiquadFilter();
          bp.type = "bandpass";
          bp.frequency.setValueAtTime(freq * 4.0, t);
          bp.frequency.exponentialRampToValueAtTime(freq * 2.0, t + 4.2);
          bp.Q.value = 1.6;
          const env = offline.createGain();
          env.gain.setValueAtTime(0.0001, t);
          env.gain.linearRampToValueAtTime(0.26, t + 0.22);
          env.gain.exponentialRampToValueAtTime(0.001, t + 4.2);
          osc.connect(bp); bp.connect(env); env.connect(droneGain);
          osc.start(t); osc.stop(t + 4.3);
        }
      }

      const rendered = await offline.startRendering();
      return encodeWavMono(rendered.getChannelData(0), sr);
    }
  }

  function encodeWavMono(samples, sr) {
    let peak = 1e-6;
    for (let i = 0; i < samples.length; i++) {
      const a = Math.abs(samples[i]);
      if (a > peak) peak = a;
    }
    const norm = 0.9 / peak;
    const len = samples.length;
    const buf = new ArrayBuffer(44 + len * 2);
    const view = new DataView(buf);
    const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + len * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sr, true);
    view.setUint32(28, sr * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, len * 2, true);
    for (let i = 0; i < len; i++) {
      const s = Math.max(-1, Math.min(1, Math.tanh(samples[i] * norm * 1.1)));
      view.setInt16(44 + i * 2, Math.round(s * 32767), true);
    }
    return new Blob([buf], { type: "audio/wav" });
  }

  root.IMLSpessaPlayer = {
    SpessaClientPlayer,
    SOUNDFONT_PRESETS,
  };
})(typeof window !== "undefined" ? window : globalThis);
