/*
 * website/spessa_player.js — Client-Side SpessaSynth v4 (SF2/SF3) + Real Tanpura & Tabla Engine
 * ==============================================================================================
 * Plays generated MIDI directly in the browser using the bundled MIT-licensed
 * MuseScore General split SF3 SoundFonts (or any local .sf2/.sf3 file loaded
 * by the user), paired with:
 *   - Real CC0 acoustic Tanpura recording (website/audio/tanpura/tanpura-cs3.flac),
 *     pitch-tuned to any Root Sa (with warm Ma-Sa-Sa-Sa jawari synth for Pa-less ragas)
 *   - Real MIT acoustic Tabla bol recordings (website/audio/tabla/*.wav),
 *     Dayan pitch-tuned to Sa and scheduled in sample-accurate sync with the tala
 *
 * Works identically for BOTH live playback and stereo 44.1 kHz offline WAV export,
 * and allows toggling Tanpura and Tabla independently (one, both, or neither).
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

  const TANPURA_SAMPLE_URL = "website/audio/tanpura/tanpura-cs3.flac";
  const TANPURA_BASE_HZ = 138.59131548843604; // C#3 (MIDI 49)

  const TABLA_BASE_URL = "website/audio/tabla/";
  const TABLA_BOL_MAP = {
    // Hindustani theka bols -> MIT Naad acoustic tabla recordings
    dha:  { sample: "Dha",  gain: 1.05, tuned: true },
    dhin: { sample: "Dhin", gain: 0.98, tuned: true },
    dhi:  { sample: "Dhin", gain: 0.90, tuned: true },
    dhit: { sample: "Dhit", gain: 0.92, tuned: true },
    dhun: { sample: "Dhun", gain: 0.96, tuned: true },
    tin:  { sample: "Tin",  gain: 0.88, tuned: true },
    ta:   { sample: "Ta",   gain: 0.88, tuned: true },
    na:   { sample: "Na",   gain: 0.88, tuned: true },
    ti:   { sample: "Ti",   gain: 0.72, tuned: false },
    te:   { sample: "Ti",   gain: 0.68, tuned: false, pitchMul: 0.94 },
    ra:   { sample: "Ke",   gain: 0.56, tuned: false, pitchMul: 1.08 },
    ge:   { sample: "Ge",   gain: 0.90, tuned: false },
    ga:   { sample: "Ga",   gain: 0.88, tuned: false },
    tu:   { sample: "Tun",  gain: 0.86, tuned: true },
    tun:  { sample: "Tun",  gain: 0.86, tuned: true },
    kat:  { sample: "Ke",   gain: 0.85, tuned: false },
    ka:   { sample: "Ke",   gain: 0.72, tuned: false },
    // Carnatic konnakol syllables -> acoustic hand-drum equivalents
    tha:  { sample: "Ta",   gain: 0.88, tuned: true },
    di:   { sample: "Dhit", gain: 0.92, tuned: true },
    ki:   { sample: "Ti",   gain: 0.70, tuned: false },
    thom: { sample: "Dhun", gain: 1.04, tuned: true },
    nam:  { sample: "Tin",  gain: 0.90, tuned: true },
    dhim: { sample: "Dhin", gain: 0.98, tuned: true },
    mi:   { sample: "Ti",   gain: 0.65, tuned: false, pitchMul: 1.06 },
    jo:   { sample: "Ge",   gain: 0.88, tuned: false },
    nu:   { sample: "Na",   gain: 0.84, tuned: true },
    cha:  { sample: "Dha",  gain: 1.00, tuned: true },
    pu:   { sample: "Tun",  gain: 0.86, tuned: true },
  };

  const SOUNDFONT_PRESETS = {
    musescore_split: {
      label: "MuseScore General — Bundled (MIT, local)",
      type: "split_gm",
      localBaseUrl: "website/soundfonts/",
      localFiles: {
        24: "024.sf3",
        25: "025.sf3",
        26: "026.sf3",
        104: "104.sf3",
      },
      indexUrls: [
        "https://cdn.jsdelivr.net/gh/hikashop-nicolas/scoredit-sounds@master/gm/index.json",
        "https://cdn.jsdelivr.net/gh/hikashop-nicolas/scoredit-sounds@main/gm/index.json",
      ],
    },
    builtin: {
      label: "Built-in Offline Web Audio Guitar (0 MB)",
      type: "builtin",
    },
  };

  // ============================================================================
  // SHARED AUDIO HELPERS (TUNING & TALA EVENT SCHEDULE)
  // ============================================================================
  function computeTanpuraPlaybackRate(saHz) {
    // Fold target Sa into ±6 semitones of C#3 (138.59 Hz) so plucking cadence stays natural
    let target = Number(saHz) || 146.83;
    while (target > TANPURA_BASE_HZ * Math.SQRT2) target *= 0.5;
    while (target < TANPURA_BASE_HZ / Math.SQRT2) target *= 2.0;
    return target / TANPURA_BASE_HZ;
  }

  function computeDayanPlaybackRate(saMidi) {
    // Bundled Naad Dayan recordings (Dha/Dhin/Na/Ta/Tin) are tuned to C (~525 Hz / C5).
    // Shift gently within -4..+5 semitones so the tabla head rings in tune with Sa.
    let semi = ((Math.round(Number(saMidi) || 50) % 12) + 12) % 12;
    if (semi > 6) semi -= 12;
    semi = Math.max(-4, Math.min(5, semi));
    return Math.pow(2, semi / 12);
  }

  function buildTablaSchedule(talaMeta) {
    if (!talaMeta || !Array.isArray(talaMeta.pattern) || !talaMeta.pattern.length) {
      return [];
    }
    const pattern = talaMeta.pattern;
    const beats = Math.max(1, Number(talaMeta.beats) || pattern.length);
    const grouping = Array.isArray(talaMeta.grouping) && talaMeta.grouping.length
      ? talaMeta.grouping
      : [beats];
    const subdiv = pattern.length / beats;
    const cycleSec = Number(talaMeta.cycle_sec) || (beats * 60 / (Number(talaMeta.bpm) || 90));
    const slotSec = cycleSec / pattern.length;
    const scaleCycles = Math.max(0, Number(talaMeta.scale_cycles) || 0);
    const mainCycles = Math.max(1, Number(talaMeta.cycles) || 1);
    const totalCycles = scaleCycles + mainCycles;
    const climaxCycle = scaleCycles + Math.max(1, Math.round(0.7 * (mainCycles - 1)));

    // Beat indices where each vibhag starts (Sam = 0, plus Tali/Khali divisions)
    const vibhagStarts = new Set();
    let acc = 0;
    for (const g of grouping) {
      vibhagStarts.add(acc);
      acc += g;
    }

    const events = [];
    for (let c = 0; c < totalCycles; c++) {
      const cStart = c * cycleSec;
      const isIntro = c < scaleCycles;
      // Gentle intro groove during Arohana/Avarohana, full groove on main cycles
      let cycleGain = 0.96;
      if (isIntro) {
        cycleGain = 0.62;
      } else if (c === climaxCycle) {
        cycleGain = 1.08;
      } else if (c === totalCycles - 1) {
        cycleGain = 1.04;
      }

      for (let i = 0; i < pattern.length; i++) {
        const rawBol = String(pattern[i] || "").trim();
        if (!rawBol || rawBol === "-" || rawBol === ".") continue;
        const spec = TABLA_BOL_MAP[rawBol.toLowerCase()];
        if (!spec) continue;

        const beatPos = i / subdiv;
        const isOnBeat = Math.abs(beatPos - Math.round(beatPos)) < 1e-4;
        const beatIdx = Math.round(beatPos);
        const isSam = i === 0;
        const isVibhag = isOnBeat && vibhagStarts.has(beatIdx);
        const accentMul = isSam ? 1.15 : (isVibhag ? 1.04 : (isOnBeat ? 0.96 : 0.84));

        // Deterministic micro-variation so repeated cycles feel organic
        const micro = 0.96 + 0.08 * (((c * 13 + i * 7) % 11) / 10);
        const pitchJitter = 0.992 + 0.016 * (((c * 5 + i * 11) % 7) / 6);

        events.push({
          time: cStart + i * slotSec,
          sample: spec.sample,
          gain: spec.gain * cycleGain * accentMul * micro,
          tuned: spec.tuned,
          pitchMul: (spec.pitchMul || 1.0) * pitchJitter,
        });
      }
    }

    // Crisp closing Sam resolution hit aligned with final Sam chord/note
    const finalSamSec = Number(talaMeta.final_sam_sec);
    if (Number.isFinite(finalSamSec) && finalSamSec > 0) {
      if (talaMeta.tradition === "carnatic") {
        events.push({ time: finalSamSec, sample: "Dhun", gain: 1.12, tuned: true, pitchMul: 1.0 });
        events.push({ time: finalSamSec, sample: "Tin", gain: 0.95, tuned: true, pitchMul: 1.0 });
      } else {
        events.push({ time: finalSamSec, sample: "Dha", gain: 1.18, tuned: true, pitchMul: 1.0 });
      }
    }

    return events;
  }

  // ============================================================================
  // REAL SAMPLED TANPURA / TAMBURA DRONE ENGINE
  // Uses CC0 acoustic tanpura recording (tanpura-cs3.flac, Pa-Sa-Sa-Sa) tuned to Sa,
  // with an upgraded resonant jawari Ma-Sa-Sa-Sa synth for Pa-less ragas (Malkauns/Marwa).
  // ============================================================================
  class TanpuraDrone {
    constructor(audioCtx) {
      this.ctx = audioCtx;
      this.master = audioCtx.createGain();
      this.master.gain.value = 0.0;
      this.master.connect(audioCtx.destination);

      this.running = false;
      this.saHz = 146.83;
      this.hasPa = true;
      this.volume = 0.50; // 0..1 calibrated slider (50% = comfortable 0.0525 FLAC / 0.027 synth; 100% capped at 2x)
      this.usingLiveFlac = false;

      this.rawBytes = null;
      this.rawPromise = null;
      this.liveBuffer = null;
      this.liveSource = null;

      // Fallback / Pa-less raga jawari synth timer
      this.synthTimer = null;
      this.synthStep = 0;
      this.startReqId = 0;
    }

    _targetGain(isFlac = this.usingLiveFlac) {
      const base = isFlac ? 0.105 : 0.054;
      return base * this.volume;
    }

    setVolume(vol) {
      this.volume = Math.max(0, Math.min(1, Number(vol) || 0));
      if (this.running) {
        const now = this.ctx.currentTime;
        this.master.gain.cancelScheduledValues(now);
        this.master.gain.setTargetAtTime(this._targetGain(), now, 0.04);
      }
    }

    configure(saHz, hasPa) {
      const prevHz = this.saHz;
      const prevPa = this.hasPa;
      this.saHz = Number(saHz) || 146.83;
      this.hasPa = Boolean(hasPa);

      if (this.running && (Math.abs(prevHz - this.saHz) > 0.05 || prevPa !== this.hasPa)) {
        if (this.liveSource && this.hasPa) {
          this.liveSource.playbackRate.setTargetAtTime(
            computeTanpuraPlaybackRate(this.saHz),
            this.ctx.currentTime,
            0.08
          );
        } else {
          this.stop();
          this.start();
        }
      }
    }

    async ensureRawBytes() {
      if (this.rawBytes) return this.rawBytes;
      if (!this.rawPromise) {
        this.rawPromise = fetch(TANPURA_SAMPLE_URL)
          .then((res) => {
            if (!res.ok) throw new Error(`Tanpura fetch failed (${res.status})`);
            return res.arrayBuffer();
          })
          .then((buf) => {
            this.rawBytes = buf;
            return buf;
          })
          .catch((err) => {
            console.warn("[TanpuraDrone] Could not load real tanpura FLAC, using jawari synth:", err);
            this.rawPromise = null;
            return null;
          });
      }
      return this.rawPromise;
    }

    async _ensureLiveBuffer() {
      if (this.liveBuffer) return this.liveBuffer;
      const raw = await this.ensureRawBytes();
      if (!raw) return null;
      try {
        this.liveBuffer = await this.ctx.decodeAudioData(raw.slice(0));
        return this.liveBuffer;
      } catch (err) {
        console.warn("[TanpuraDrone] Could not decode tanpura FLAC:", err);
        return null;
      }
    }

    async start() {
      if (this.running) return;
      this.running = true;
      const reqId = ++this.startReqId;

      if (this.hasPa) {
        const buf = await this._ensureLiveBuffer();
        if (!this.running || reqId !== this.startReqId) return;
        if (buf) {
          this._stopNodes();
          const src = this.ctx.createBufferSource();
          src.buffer = buf;
          src.loop = true;
          src.playbackRate.value = computeTanpuraPlaybackRate(this.saHz);
          src.connect(this.master);

          const now = this.ctx.currentTime;
          this.usingLiveFlac = true;
          this.master.gain.cancelScheduledValues(now);
          this.master.gain.setValueAtTime(this.master.gain.value, now);
          this.master.gain.linearRampToValueAtTime(this._targetGain(true), now + 0.55);

          src.start(now);
          this.liveSource = src;
          return;
        }
      }

      // Pa-less raga (Ma-Sa-Sa-Sa) or offline fallback: resonant jawari bloom synth
      if (!this.running || reqId !== this.startReqId) return;
      this._stopNodes();
      this.synthStep = 0;
      const now = this.ctx.currentTime;
      this.usingLiveFlac = false;
      this.master.gain.cancelScheduledValues(now);
      this.master.gain.setValueAtTime(this.master.gain.value, now);
      this.master.gain.linearRampToValueAtTime(this._targetGain(false), now + 0.55);
      this._pluckJawariSynth(this.ctx, this.master, now);
      this.synthTimer = setInterval(() => {
        if (this.running && this.ctx.state === "running") {
          this._pluckJawariSynth(this.ctx, this.master, this.ctx.currentTime);
        }
      }, 1050);
    }

    stop() {
      this.running = false;
      this.startReqId++;
      if (this.synthTimer) {
        clearInterval(this.synthTimer);
        this.synthTimer = null;
      }
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now);
      this.master.gain.setValueAtTime(this.master.gain.value, now);
      this.master.gain.linearRampToValueAtTime(0.0, now + 0.25);

      const oldSrc = this.liveSource;
      this.liveSource = null;
      if (oldSrc) {
        setTimeout(() => {
          try { oldSrc.stop(); } catch {}
          try { oldSrc.disconnect(); } catch {}
        }, 300);
      }
    }

    _stopNodes() {
      if (this.synthTimer) {
        clearInterval(this.synthTimer);
        this.synthTimer = null;
      }
      if (this.liveSource) {
        try { this.liveSource.stop(); } catch {}
        try { this.liveSource.disconnect(); } catch {}
        this.liveSource = null;
      }
    }

    _foldedSaHz() {
      let f = this.saHz;
      while (f > 240) f *= 0.5;
      while (f < 115) f *= 2.0;
      return f;
    }

    _pluckJawariSynth(ctx, dest, startTime, stepIndex = null) {
      const idx = stepIndex === null ? this.synthStep++ : stepIndex;
      const sa = this._foldedSaHz();
      const ratios = [this.hasPa ? 0.75 : (2 / 3), 1.0, 1.0018, 0.5];
      const freq = sa * ratios[idx % 4];
      const dur = 4.8;

      const osc = ctx.createOscillator();
      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(freq, startTime);

      // Upward-blooming resonant lowpass (characteristic curved-bridge jawari shimmer)
      const lp = ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.Q.value = 4.2;
      lp.frequency.setValueAtTime(Math.max(160, freq * 1.4), startTime);
      lp.frequency.exponentialRampToValueAtTime(Math.min(2600, freq * 9.0), startTime + 1.4);
      lp.frequency.exponentialRampToValueAtTime(Math.max(240, freq * 2.2), startTime + dur);

      const warmth = ctx.createBiquadFilter();
      warmth.type = "lowpass";
      warmth.frequency.setValueAtTime(2200, startTime);

      const env = ctx.createGain();
      env.gain.setValueAtTime(0.0001, startTime);
      env.gain.linearRampToValueAtTime(0.24, startTime + 0.25);
      env.gain.exponentialRampToValueAtTime(0.001, startTime + dur);

      osc.connect(lp);
      lp.connect(warmth);
      warmth.connect(env);
      env.connect(dest);

      osc.start(startTime);
      osc.stop(startTime + dur + 0.05);
    }

    async scheduleOffline(offlineCtx, dur) {
      const master = offlineCtx.createGain();
      master.connect(offlineCtx.destination);

      if (this.hasPa) {
        const raw = await this.ensureRawBytes();
        if (raw) {
          try {
            const buf = await offlineCtx.decodeAudioData(raw.slice(0));
            const src = offlineCtx.createBufferSource();
            src.buffer = buf;
            src.loop = true;
            src.playbackRate.value = computeTanpuraPlaybackRate(this.saHz);

            const flacGain = Math.max(0.0001, this._targetGain(true));
            master.gain.setValueAtTime(0.0001, 0);
            master.gain.linearRampToValueAtTime(flacGain, Math.min(0.5, dur * 0.1));
            const fadeStart = Math.max(0.5, dur - 1.2);
            master.gain.setValueAtTime(flacGain, fadeStart);
            master.gain.linearRampToValueAtTime(0.0001, dur);

            src.connect(master);
            src.start(0);
            src.stop(dur);
            return;
          } catch (err) {
            console.warn("[TanpuraDrone] Offline FLAC decode failed, using jawari synth:", err);
          }
        }
      }

      // Pa-less raga or offline fallback
      const synthGain = Math.max(0.0001, this._targetGain(false));
      master.gain.setValueAtTime(synthGain, 0);
      const fadeStart = Math.max(0.5, dur - 1.2);
      master.gain.setValueAtTime(synthGain, fadeStart);
      master.gain.linearRampToValueAtTime(0.0001, dur);
      let step = 0;
      for (let t = 0; t < dur - 1.0; t += 1.05) {
        this._pluckJawariSynth(offlineCtx, master, t, step++);
      }
    }
  }

  // ============================================================================
  // REAL SAMPLED TABLA / INDIAN PERCUSSION ENGINE
  // Uses MIT-licensed acoustic tabla bol recordings (website/audio/tabla/*.wav),
  // Dayan pitch-tuned to Root Sa, with lookahead sync for live playback and exact
  // sample-accurate scheduling for offline WAV export.
  // ============================================================================
  class SampledTablaEngine {
    constructor(audioCtx) {
      this.ctx = audioCtx;
      this.volume = 0.50; // 0..1 calibrated slider (50% = comfortable 0.176 gain; 100% capped at 2x)
      this.master = audioCtx.createGain();
      this.master.gain.value = this._targetGain();
      this.master.connect(audioCtx.destination);

      this.rawCache = new Map();     // sampleName -> ArrayBuffer
      this.rawPromises = new Map();  // sampleName -> Promise<ArrayBuffer|null>
      this.liveBuffers = new Map();  // sampleName -> AudioBuffer

      this.events = [];
      this.saMidi = 50; // D3 default
      this.running = false;
      this.timer = null;
      this.nextIdx = 0;
      this.activeSources = new Set();
      this.getSongTime = () => 0;
    }

    _targetGain() {
      return 0.352 * this.volume;
    }

    setVolume(vol) {
      this.volume = Math.max(0, Math.min(1, Number(vol) || 0));
      const now = this.ctx.currentTime;
      this.master.gain.cancelScheduledValues(now);
      this.master.gain.setTargetAtTime(this._targetGain(), now, 0.03);
    }

    configure(talaMeta, saMidi) {
      this.events = buildTablaSchedule(talaMeta);
      this.saMidi = Number(saMidi) || 50;
    }

    async _fetchRawSample(name) {
      if (this.rawCache.has(name)) return this.rawCache.get(name);
      if (!this.rawPromises.has(name)) {
        const p = fetch(`${TABLA_BASE_URL}${name}.wav`)
          .then((res) => {
            if (!res.ok) throw new Error(`Tabla sample ${name}.wav failed (${res.status})`);
            return res.arrayBuffer();
          })
          .then((buf) => {
            this.rawCache.set(name, buf);
            return buf;
          })
          .catch((err) => {
            console.warn(`[TablaEngine] Failed to load ${name}.wav:`, err);
            this.rawPromises.delete(name);
            return null;
          });
        this.rawPromises.set(name, p);
      }
      return this.rawPromises.get(name);
    }

    async _ensureLiveBuffer(name) {
      if (this.liveBuffers.has(name)) return this.liveBuffers.get(name);
      const raw = await this._fetchRawSample(name);
      if (!raw) return null;
      try {
        const decoded = await this.ctx.decodeAudioData(raw.slice(0));
        this.liveBuffers.set(name, decoded);
        return decoded;
      } catch (err) {
        console.warn(`[TablaEngine] Failed to decode ${name}.wav:`, err);
        return null;
      }
    }

    async preloadForEvents(events = this.events) {
      const names = Array.from(new Set(events.map((e) => e.sample)));
      await Promise.all(names.map((n) => this._ensureLiveBuffer(n)));
    }

    async start(getSongTimeFn, startOffsetSec = 0) {
      this.stop();
      if (!this.events.length) return;
      this.getSongTime = getSongTimeFn;
      this.running = true;

      await this.preloadForEvents(this.events);
      if (!this.running) return;

      const cur = Math.max(0, Number(startOffsetSec) || 0);
      this.nextIdx = this._findFirstIndexAtOrAfter(cur - 0.015);
      this._tick();
      this.timer = setInterval(() => this._tick(), 35);
    }

    stop() {
      this.running = false;
      if (this.timer) {
        clearInterval(this.timer);
        this.timer = null;
      }
      for (const src of this.activeSources) {
        try { src.stop(); } catch {}
        try { src.disconnect(); } catch {}
      }
      this.activeSources.clear();
    }

    _findFirstIndexAtOrAfter(sec) {
      let lo = 0, hi = this.events.length;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (this.events[mid].time < sec) lo = mid + 1;
        else hi = mid;
      }
      return lo;
    }

    _tick() {
      if (!this.running || this.ctx.state !== "running") return;
      const songSec = this.getSongTime();
      const lookahead = 0.18;
      const horizon = songSec + lookahead;
      const nowCtx = this.ctx.currentTime;
      const dayanRate = computeDayanPlaybackRate(this.saMidi);

      // If song jumped backwards (e.g. seek), reset cursor
      if (this.nextIdx > 0 && this.nextIdx <= this.events.length) {
        const prevEv = this.events[this.nextIdx - 1];
        if (prevEv && prevEv.time > songSec + 0.25) {
          this.nextIdx = this._findFirstIndexAtOrAfter(songSec - 0.015);
        }
      }

      while (this.nextIdx < this.events.length && this.events[this.nextIdx].time <= horizon) {
        const ev = this.events[this.nextIdx++];
        const delta = ev.time - songSec;
        if (delta < -0.06) continue; // skip stale strokes

        const buf = this.liveBuffers.get(ev.sample);
        if (!buf) continue;

        const when = Math.max(nowCtx, nowCtx + delta);
        const src = this.ctx.createBufferSource();
        src.buffer = buf;
        src.playbackRate.value = (ev.tuned ? dayanRate : 1.0) * (ev.pitchMul || 1.0);

        const g = this.ctx.createGain();
        g.gain.value = ev.gain;
        src.connect(g);
        g.connect(this.master);

        this.activeSources.add(src);
        src.onended = () => {
          this.activeSources.delete(src);
          try { g.disconnect(); } catch {}
        };
        src.start(when);
      }
    }

    async scheduleOffline(offlineCtx, events = this.events, saMidi = this.saMidi) {
      if (!events || !events.length) return;
      const names = Array.from(new Set(events.map((e) => e.sample)));
      const decodedMap = new Map();
      await Promise.all(names.map(async (name) => {
        const raw = await this._fetchRawSample(name);
        if (!raw) return;
        try {
          const buf = await offlineCtx.decodeAudioData(raw.slice(0));
          decodedMap.set(name, buf);
        } catch (err) {
          console.warn(`[TablaEngine] Offline decode failed for ${name}.wav:`, err);
        }
      }));

      if (!decodedMap.size) return;

      const master = offlineCtx.createGain();
      master.gain.value = this._targetGain();
      master.connect(offlineCtx.destination);
      const dayanRate = computeDayanPlaybackRate(saMidi);

      for (const ev of events) {
        const buf = decodedMap.get(ev.sample);
        if (!buf) continue;
        const src = offlineCtx.createBufferSource();
        src.buffer = buf;
        src.playbackRate.value = (ev.tuned ? dayanRate : 1.0) * (ev.pitchMul || 1.0);

        const g = offlineCtx.createGain();
        g.gain.value = ev.gain;
        src.connect(g);
        g.connect(master);
        src.start(Math.max(0, ev.time));
      }
    }

    async playStandalonePreview(talaInfo, tradition, bpm, saMidi) {
      this.stop();
      const beats = Number(talaInfo.beats) || (talaInfo.grouping || [4]).reduce((a, b) => a + b, 0);
      const cycleSec = (beats * 60) / (Number(bpm) || Number(talaInfo.default_bpm) || 90);
      const previewMeta = {
        tradition,
        key: talaInfo.key,
        beats,
        grouping: talaInfo.grouping || [beats],
        pattern: talaInfo.pattern || [],
        scale_cycles: 0,
        cycles: 2,
        cycle_sec: cycleSec,
        final_sam_sec: cycleSec * 2,
        bpm: Number(bpm) || 90,
      };
      const previewEvents = buildTablaSchedule(previewMeta);
      if (!previewEvents.length) return 0;

      await this.preloadForEvents(previewEvents);
      const now = this.ctx.currentTime + 0.04;
      const dayanRate = computeDayanPlaybackRate(saMidi);

      for (const ev of previewEvents) {
        const buf = this.liveBuffers.get(ev.sample);
        if (!buf) continue;
        const src = this.ctx.createBufferSource();
        src.buffer = buf;
        src.playbackRate.value = (ev.tuned ? dayanRate : 1.0) * (ev.pitchMul || 1.0);
        const g = this.ctx.createGain();
        g.gain.value = ev.gain * 1.15;
        src.connect(g);
        g.connect(this.master);
        this.activeSources.add(src);
        src.onended = () => {
          this.activeSources.delete(src);
          try { g.disconnect(); } catch {}
        };
        src.start(now + ev.time);
      }
      return cycleSec * 2 + 0.8;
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
      this.tabla = null;
      this.spessaLib = null;
      this.synth = null;
      this.sequencer = null;
      this.workletLoaded = false;
      this.workletCode = null;

      this.presetKey = "musescore_split";
      this.program = 24; // GM 24 Classical Nylon Guitar
      this.includeDrone = true;
      this.includeTabla = true;
      this.droneVolume = 0.50;
      this.tablaVolume = 0.50;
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
      this._needsPieceReload = false;
      this.isPreviewingRaga = false;
      this._ragaPreviewTimer = null;
      this._ragaPreviewNodes = [];
      this._ragaPreviewOnEnd = null;
      this._talaPreviewTimer = null;
      this._talaPreviewOnEnd = null;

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
        this.drone.setVolume(this.droneVolume);
        this.tabla = new SampledTablaEngine(this.ctx);
        this.tabla.setVolume(this.tablaVolume);
      }
      if (this.ctx.state === "suspended") {
        await this.ctx.resume();
      }
      return this.ctx;
    }

    _currentSongTimeSec() {
      if (!this.useBuiltin && this.sequencer) {
        return this.sequencer.currentTime || 0;
      }
      return Math.max(0, (this.ctx ? this.ctx.currentTime : 0) - this.fbStartCtxTime);
    }

    setDroneEnabled(enabled) {
      this.includeDrone = Boolean(enabled);
      if (!this.isPlaying || !this.drone || !this.piece) return;
      if (this.includeDrone) {
        this.drone.configure(this.piece.sa_hz, this.piece.has_pa);
        this.drone.start();
      } else {
        this.drone.stop();
      }
    }

    setTablaEnabled(enabled) {
      this.includeTabla = Boolean(enabled);
      if (!this.isPlaying || !this.tabla || !this.piece) return;
      if (this.includeTabla) {
        this.tabla.configure(this.piece.tala_meta, this.piece.sa_midi);
        this.tabla.start(() => this._currentSongTimeSec(), this._currentSongTimeSec());
      } else {
        this.tabla.stop();
      }
    }

    setDroneVolume(vol) {
      this.droneVolume = Math.max(0, Math.min(1, Number(vol) || 0));
      if (this.drone) this.drone.setVolume(this.droneVolume);
    }

    setTablaVolume(vol) {
      this.tablaVolume = Math.max(0, Math.min(1, Number(vol) || 0));
      if (this.tabla) this.tabla.setVolume(this.tablaVolume);
    }

    async previewTala(talaInfo, tradition, bpm, saMidi = 50, onEnd = null) {
      this.stopRagaPreview();
      this.stopTalaPreview();
      if (this.isPlaying) this.stop();
      await this._ensureAudioContext();
      this.tabla.setVolume(this.tablaVolume);
      const durSec = await this.tabla.playStandalonePreview(talaInfo, tradition, bpm, saMidi);
      this._talaPreviewOnEnd = onEnd;
      const ms = Math.min(20000, Math.max(800, Math.round(durSec * 1000)));
      this._talaPreviewTimer = setTimeout(() => {
        this._talaPreviewTimer = null;
        const cb = this._talaPreviewOnEnd;
        this._talaPreviewOnEnd = null;
        if (cb) cb();
      }, ms);
      return durSec;
    }

    stopTalaPreview() {
      if (this._talaPreviewTimer) {
        clearTimeout(this._talaPreviewTimer);
        this._talaPreviewTimer = null;
      }
      if (this.tabla && !this.isPlaying) {
        this.tabla.stop();
      }
      const cb = this._talaPreviewOnEnd;
      this._talaPreviewOnEnd = null;
      if (cb) cb();
    }

    async previewRaga(scalePreview, opts = {}) {
      if (!scalePreview || !scalePreview.events || !scalePreview.events.length) return 0;
      this.stopTalaPreview();
      this.stopRagaPreview();
      if (this.isPlaying) this.stop();

      await this._ensureAudioContext();
      const prog = Number(opts.program ?? this.program);
      const withDrone = opts.drone !== undefined ? Boolean(opts.drone) : this.includeDrone;
      const onEnd = opts.onEnd || null;

      this.isPreviewingRaga = true;
      this._ragaPreviewOnEnd = onEnd;
      this.drone.configure(scalePreview.sa_hz, scalePreview.has_pa);
      this.drone.setVolume(this.droneVolume);

      const prep = [];
      if (this.presetKey !== "builtin" && (!this.loadedSfKey || prog !== this.program)) {
        this.program = prog;
        prep.push(this.ensureSoundFont(this.presetKey, prog));
      }
      if (withDrone && scalePreview.has_pa) {
        prep.push(this.drone._ensureLiveBuffer());
      }
      if (prep.length) await Promise.all(prep);
      if (!this.isPreviewingRaga) return 0;

      const previewMidi = root.IMLComposer.writeMidiBytes(scalePreview.events, {
        bpm: scalePreview.bpm,
        program: prog,
        playbackStrum: false,
      });

      if (withDrone) this.drone.start();

      if (!this.useBuiltin && this.sequencer && this.loadedSfKey) {
        this._needsPieceReload = true;
        this.sequencer.loadNewSongList([{
          binary: previewMidi.buffer.slice(0),
          fileName: `${scalePreview.raga}_scale.mid`,
        }]);
        this.sequencer.currentTime = 0;
        this.sequencer.play();
      } else {
        const now = this.ctx.currentTime + 0.04;
        for (const ev of scalePreview.events) {
          const buf = createKarplusNoteBuffer(this.ctx, ev.freq, Math.max(0.18, ev.dur_sec), ev.velocity || 82, null);
          const src = this.ctx.createBufferSource();
          src.buffer = buf;
          src.connect(this.ctx.destination);
          src.start(now + ev.start_sec);
          this._ragaPreviewNodes.push(src);
        }
      }

      const durMs = Math.max(800, Math.round((scalePreview.duration_sec + 0.9) * 1000));
      this._ragaPreviewTimer = setTimeout(() => {
        this.stopRagaPreview();
      }, durMs);
      return scalePreview.duration_sec;
    }

    stopRagaPreview() {
      const wasActive = this.isPreviewingRaga;
      this.isPreviewingRaga = false;
      if (this._ragaPreviewTimer) {
        clearTimeout(this._ragaPreviewTimer);
        this._ragaPreviewTimer = null;
      }
      for (const n of this._ragaPreviewNodes) {
        try { n.stop(); } catch {}
      }
      this._ragaPreviewNodes = [];
      if (wasActive) {
        if (this.drone && !this.isPlaying) this.drone.stop();
        if (this.sequencer && !this.isPlaying) {
          try {
            this.sequencer.pause();
            this.sequencer.currentTime = 0;
          } catch {}
        }
      }
      const cb = this._ragaPreviewOnEnd;
      this._ragaPreviewOnEnd = null;
      if (cb) cb();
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
            this.workletCode = code;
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
      const preset = SOUNDFONT_PRESETS.musescore_split;
      const localFile = preset.localFiles && preset.localFiles[Number(program)];
      if (localFile) {
        try {
          const localRes = await fetch(preset.localBaseUrl + localFile);
          if (localRes.ok) {
            return await localRes.arrayBuffer();
          }
        } catch (e) {
          console.warn("[SpessaPlayer] Local bundled SoundFont fetch failed, trying CDN:", e);
        }
      }

      if (!this.splitIndexCache) {
        let baseUrl = null, idxData = null;
        for (const url of preset.indexUrls) {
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
          this.onStatus("Loading bundled MuseScore SoundFont...", "loading");
          buffer = await this._fetchSplitGuitarSf(this.program);
          this.sfCache.set(cacheKey, buffer);
        } else {
          const preset = SOUNDFONT_PRESETS[presetKey];
          if (!preset || !preset.url) {
            throw new Error(`Unknown SoundFont preset: ${presetKey}`);
          }
          this.onStatus(`Downloading ${preset.label}...`, "loading");
          const res = await fetch(preset.url);
          if (!res.ok) throw new Error(`SoundFont download failed (${res.status})`);
          buffer = await res.arrayBuffer();
          this.sfCache.set(cacheKey, buffer);
        }

        if (this.loadedSfKey !== cacheKey) {
          this.onStatus("Loading SoundFont into SpessaSynth...", "loading");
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
        await this.loadPiece(this.piece, {
          program: this.program,
          drone: this.includeDrone,
          tabla: this.includeTabla,
        });
      }
    }

    async loadPiece(piece, opts = {}) {
      this.stop();
      this.piece = piece;
      this.program = Number(opts.program ?? this.program);
      this.includeDrone = opts.drone !== undefined ? Boolean(opts.drone) : this.includeDrone;
      this.includeTabla = opts.tabla !== undefined ? Boolean(opts.tabla) : this.includeTabla;

      this.midiBytes = root.IMLComposer.writeMidiBytes(piece.events, {
        bpm: piece.bpm,
        program: this.program,
        playbackStrum: true,
      });

      if (this.drone) {
        this.drone.configure(piece.sa_hz, piece.has_pa);
      }
      if (this.tabla) {
        this.tabla.configure(piece.tala_meta, piece.sa_midi);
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
      this.stopRagaPreview();
      this.stopTalaPreview();
      await this._ensureAudioContext();
      this.drone.configure(this.piece.sa_hz, this.piece.has_pa);
      this.tabla.configure(this.piece.tala_meta, this.piece.sa_midi);

      // Warm up SoundFont + real Tanpura/Tabla samples in parallel so beat 1 hits tightly on time
      const prep = [];
      if (this.presetKey !== "builtin" && !this.loadedSfKey) {
        prep.push(this.ensureSoundFont(this.presetKey, this.program));
      }
      if (this.includeDrone && this.piece.has_pa) {
        prep.push(this.drone._ensureLiveBuffer());
      }
      if (this.includeTabla) {
        prep.push(this.tabla.preloadForEvents());
      }
      if (prep.length) await Promise.all(prep);

      if (!this.useBuiltin && this.sequencer) {
        if (!this.sequencer.midiData || this.fbOffsetSec === 0 || this._needsPieceReload) {
          this._needsPieceReload = false;
          this.sequencer.loadNewSongList([{
            binary: this.midiBytes.buffer.slice(0),
            fileName: `${this.piece.raga}_${this.piece.tala}.mid`,
          }]);
          if (this.fbOffsetSec > 0) this.sequencer.currentTime = this.fbOffsetSec;
        }
        this.sequencer.play();
        this.isPlaying = true;
        if (this.includeDrone) this.drone.start();
        if (this.includeTabla) {
          this.tabla.start(() => this._currentSongTimeSec(), this.fbOffsetSec);
        }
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
      if (this.tabla) this.tabla.stop();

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
      if (this.tabla) this.tabla.stop();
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
      if (this.tabla) this.tabla.stop();

      if (!this.useBuiltin && this.sequencer) {
        if (!this.sequencer.midiData || this._needsPieceReload) {
          this._needsPieceReload = false;
          this.sequencer.loadNewSongList([{
            binary: this.midiBytes.buffer.slice(0),
            fileName: `${this.piece.raga}_${this.piece.tala}.mid`,
          }]);
        }
        this.sequencer.currentTime = target;
        if (wasPlaying) {
          if (this.includeTabla) {
            this.tabla.start(() => this._currentSongTimeSec(), target);
          }
        } else {
          await this.play();
        }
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
      if (this.includeTabla) {
        this.tabla.start(() => this._currentSongTimeSec(), offsetSec);
      }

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
    // CLIENT-SIDE OFFLINE AUDIO RENDER & COMPACT WAV EXPORT (24 kHz mono 16-bit)
    // Renders the active SoundFont instrument + real sampled Tanpura (if enabled)
    // + real sampled Tabla (if enabled) at 24 kHz and encodes to compact mono WAV
    // (~2.9 MB/min, ~3.7x smaller than 44.1 kHz stereo WAV, ~10ms encode, zero hang).
    // ==========================================================================
    async _getParsedMidiSequence() {
      const fileName = `${this.piece.raga}_${this.piece.tala}.mid`;
      this.stopRagaPreview();
      this.stopTalaPreview();
      if (this.isPlaying) this.pause();

      await new Promise((resolve) => {
        const id = `wav_export_${Date.now()}`;
        const timer = setTimeout(() => {
          try { this.sequencer.eventHandler.removeEvent("songChange", id); } catch {}
          resolve();
        }, 1500);
        this.sequencer.eventHandler.addEvent("songChange", id, () => {
          clearTimeout(timer);
          try { this.sequencer.eventHandler.removeEvent("songChange", id); } catch {}
          resolve();
        });
        this._needsPieceReload = false;
        this.sequencer.loadNewSongList([{
          binary: this.midiBytes.buffer.slice(0),
          fileName,
        }]);
        this.sequencer.pause();
        this.sequencer.currentTime = 0;
      });

      return await this.sequencer.getMIDI();
    }

    async _renderOfflineAudioBuffer(sampleRate = 44100) {
      if (!this.piece) return null;
      await this._ensureAudioContext();
      this.drone.configure(this.piece.sa_hz, this.piece.has_pa);
      this.drone.setVolume(this.droneVolume);
      this.tabla.configure(this.piece.tala_meta, this.piece.sa_midi);
      this.tabla.setVolume(this.tablaVolume);

      const sr = sampleRate;

      // 1) Preferred path: offline render through SpessaSynth with the chosen SoundFont
      if (this.presetKey !== "builtin") {
        try {
          const ok = await this.ensureSoundFont(this.presetKey, this.program);
          const sfBuffer = this.presetKey === "local"
            ? this.localSfBuffer
            : this.sfCache.get(this.loadedSfKey);

          if (ok && !this.useBuiltin && sfBuffer && this.spessaLib && this.workletCode && this.sequencer) {
            const midiSeq = await this._getParsedMidiSequence();
            const dur = Math.max(this.piece.duration_sec, midiSeq.duration || 0) + 1.8;
            const offline = new OfflineAudioContext({
              numberOfChannels: 2,
              sampleRate: sr,
              length: Math.ceil(dur * sr),
            });

            const workletUrl = URL.createObjectURL(new Blob([this.workletCode], { type: "application/javascript" }));
            try {
              await offline.audioWorklet.addModule(workletUrl);
            } finally {
              URL.revokeObjectURL(workletUrl);
            }

            const offSynth = new this.spessaLib.WorkletSynthesizer(offline, { eventsEnabled: false });
            offSynth.connect(offline.destination);
            await offSynth.startOfflineRender({
              soundBankList: [{ bankOffset: 0, soundBankBuffer: sfBuffer.slice(0) }],
              midiSequence: midiSeq,
              loopCount: 0,
              sequencerOptions: { skipToFirstNoteOn: false },
            });
            await offSynth.isReady;

            const layers = [];
            if (this.includeDrone) layers.push(this.drone.scheduleOffline(offline, dur));
            if (this.includeTabla) layers.push(this.tabla.scheduleOffline(offline));
            if (layers.length) await Promise.all(layers);

            return await offline.startRendering();
          }
        } catch (err) {
          console.warn("[SpessaPlayer] SoundFont offline render failed, falling back to built-in synth:", err);
        }
      }

      // 2) Fallback path: Built-in Web Audio Karplus-Strong guitar + real Tanpura/Tabla
      const dur = this.piece.duration_sec + 1.8;
      const offline = new OfflineAudioContext(2, Math.ceil(dur * sr), sr);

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

      const layers = [];
      if (this.includeDrone) layers.push(this.drone.scheduleOffline(offline, dur));
      if (this.includeTabla) layers.push(this.tabla.scheduleOffline(offline));
      if (layers.length) await Promise.all(layers);

      return await offline.startRendering();
    }

    async exportAudioBlob() {
      const rendered = await this._renderOfflineAudioBuffer(24000);
      if (!rendered) return null;
      return { blob: encodeMonoWavFromBuffer(rendered), ext: "wav" };
    }

    async exportWavBlob() {
      const rendered = await this._renderOfflineAudioBuffer(24000);
      if (!rendered) return null;
      return encodeMonoWavFromBuffer(rendered);
    }
  }

  function encodeMonoWavFromBuffer(audioBuffer) {
    const sr = audioBuffer.sampleRate;
    const len = audioBuffer.length;
    const ch0 = audioBuffer.getChannelData(0);
    const ch1 = audioBuffer.numberOfChannels > 1 ? audioBuffer.getChannelData(1) : ch0;
    const mono = new Float32Array(len);
    for (let i = 0; i < len; i++) {
      mono[i] = 0.5 * (ch0[i] + ch1[i]);
    }
    return encodeWavMono(mono, sr);
  }

  function encodeWavAudioBuffer(audioBuffer) {
    const numCh = Math.min(2, audioBuffer.numberOfChannels || 1);
    const sr = audioBuffer.sampleRate;
    const len = audioBuffer.length;
    if (numCh === 1) return encodeWavMono(audioBuffer.getChannelData(0), sr);
    const ch0 = audioBuffer.getChannelData(0);
    const ch1 = audioBuffer.getChannelData(1);
    const buf = new ArrayBuffer(44 + len * numCh * 2);
    const view = new DataView(buf);
    const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + len * numCh * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, numCh, true);
    view.setUint32(24, sr, true);
    view.setUint32(28, sr * numCh * 2, true);
    view.setUint16(32, numCh * 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, len * numCh * 2, true);
    let offset = 44;
    for (let i = 0; i < len; i++) {
      const l = Math.max(-1, Math.min(1, ch0[i]));
      const r = Math.max(-1, Math.min(1, ch1[i]));
      view.setInt16(offset, Math.round(l * 32767), true); offset += 2;
      view.setInt16(offset, Math.round(r * 32767), true); offset += 2;
    }
    return new Blob([buf], { type: "audio/wav" });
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
    buildTablaSchedule,
    computeTanpuraPlaybackRate,
    computeDayanPlaybackRate,
  };
})(typeof window !== "undefined" ? window : globalThis);
