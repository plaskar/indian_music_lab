/* Indian Music Lab — Raga & Tala Improviser Frontend */

const state = {
  lang: (typeof localStorage !== "undefined" && localStorage.getItem("iml_lang")) || "en",
  catalog: null,
  tradition: "hindustani",
  selectedRaga: { hindustani: "yaman", carnatic: "kalyani" },
  selectedTala: { hindustani: "teental", carnatic: "adi" },
  events: [],
  tabText: "",
  lastData: null,
  lastMeta: null,
  activeNoteIdx: -1,
  clientBlobUrls: [],
  spessa: null,
};

const $ = (id) => document.getElementById(id);

function dict() {
  const all = window.IML_I18N || {};
  return all[state.lang] || all.en || {};
}

function t(key, vars = {}) {
  let s = dict()[key];
  if (s === undefined) {
    s = (window.IML_I18N && window.IML_I18N.en && window.IML_I18N.en[key]) || key;
  }
  return String(s).replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? vars[k] : `{${k}}`));
}

function ragaDisplayName(r) {
  const map = dict().ragaNames || {};
  return map[r.key] || r.name;
}

function talaDisplayName(tl) {
  const map = dict().talaNames || {};
  return map[tl.key] || tl.name;
}

function sectionDisplayName(sec) {
  const map = dict().sections || {};
  return map[sec] || sec;
}

function beatUnitLabel(label) {
  if (label === "matras") return t("beatLabelMatras");
  if (label === "aksharas") return t("beatLabelAksharas");
  return label;
}

function applyLanguage(lang) {
  if (!window.IML_I18N || !window.IML_I18N[lang]) lang = "en";
  state.lang = lang;
  try { localStorage.setItem("iml_lang", lang); } catch {}
  document.documentElement.lang = lang;
  document.title = t("pageTitle");

  $("brand-mark").textContent = t("brandMark");
  $("brand-title").textContent = t("brandTitle");
  $("brand-sub").textContent = t("brandSub");

  document.querySelectorAll(".lang-btn").forEach((b) => {
    const active = b.dataset.lang === lang;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });

  $("empty-main").innerHTML = t("emptyMain");
  $("empty-sub").textContent = t("emptySub");

  if (!$("btn-preview-tala").disabled) {
    $("btn-preview-tala").textContent = t("previewTala");
  }

  $("server-status").textContent = t("clientReady");
  if (state.catalog) {
    renderSidebar();
    renderSelectionDetails();
  }
  if (state.lastData) {
    renderPieceStats(state.lastData);
    renderLiveFlow($("view-flow"), state.events, "swar", state.lastData.sa);
    renderLiveFlow($("view-notes"), state.events, "western", state.lastData.sa);
    renderGuitarTab(state.lastData.guitar_tab);
    if (state.activeNoteIdx >= 0) {
      const idx = state.activeNoteIdx;
      state.activeNoteIdx = -1;
      highlightNote(idx);
    }
  }
}

function init() {
  initSpessaPlayer();
  bindUI();
  applyLanguage(state.lang);

  // Bootstrap directly from bundled JS catalog (100% client-side, zero server required)
  if (window.IML_CATALOG) {
    state.catalog = window.IML_CATALOG;
    renderSidebar();
    renderSelectionDetails();
  }
  syncVolumeControls();
  $("server-dot").classList.add("ok");
  $("server-status").textContent = t("clientReady");
}

function syncVolumeControls() {
  let dronePct = Number($("ctrl-drone-vol").value);
  let tablaPct = Number($("ctrl-tabla-vol").value);
  try {
    const savedD = localStorage.getItem("iml_drone_vol");
    const savedT = localStorage.getItem("iml_tabla_vol");
    if (savedD !== null && !Number.isNaN(Number(savedD))) dronePct = Math.max(0, Math.min(100, Number(savedD)));
    if (savedT !== null && !Number.isNaN(Number(savedT))) tablaPct = Math.max(0, Math.min(100, Number(savedT)));
  } catch {}
  $("ctrl-drone-vol").value = String(dronePct);
  $("val-drone-vol").textContent = `${dronePct}%`;
  $("ctrl-drone-vol").disabled = !$("ctrl-drone").checked;

  $("ctrl-tabla-vol").value = String(tablaPct);
  $("val-tabla-vol").textContent = `${tablaPct}%`;
  $("ctrl-tabla-vol").disabled = !$("ctrl-tabla").checked;

  if (state.spessa) {
    state.spessa.setDroneVolume(dronePct / 100);
    state.spessa.setTablaVolume(tablaPct / 100);
  }
}

function initSpessaPlayer() {
  if (!window.IMLSpessaPlayer) return;
  state.spessa = new window.IMLSpessaPlayer.SpessaClientPlayer({
    onStatus: (msg, kind) => {
      const el = $("spessa-status");
      if (!el) return;
      el.textContent = msg;
      el.className = "spessa-status" + (kind ? ` status-${kind}` : "");
    },
    onTimeUpdate: (cur, dur, playing) => {
      const seek = $("spessa-seek");
      const timeEl = $("spessa-time");
      const playBtn = $("btn-spessa-play");
      if (seek && dur > 0) {
        seek.max = String(dur);
        seek.value = String(cur);
      }
      if (timeEl) {
        timeEl.textContent = `${fmtTime(cur)} / ${fmtTime(dur)}`;
      }
      if (playBtn) {
        playBtn.textContent = playing ? "⏸ Pause" : "▶ Play";
      }
      if (playing) {
        syncPlayingTime(cur);
      }
    },
    onEnded: () => {
      const playBtn = $("btn-spessa-play");
      if (playBtn) playBtn.textContent = "▶ Play";
      highlightNote(-1);
    },
  });
}

function fmtTime(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function bindUI() {
  // Language switcher (EN / HI / BN)
  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyLanguage(btn.dataset.lang));
  });

  // SpessaSynth transport & SoundFont controls
  $("btn-spessa-play").addEventListener("click", async () => {
    if (!state.spessa || !state.lastData) return;
    if (state.spessa.isPlaying) {
      state.spessa.pause();
    } else {
      await state.spessa.play();
    }
  });
  $("btn-spessa-stop").addEventListener("click", () => {
    if (state.spessa) state.spessa.stop();
    highlightNote(-1);
  });
  $("spessa-seek").addEventListener("input", (e) => {
    if (state.spessa && state.lastData) {
      state.spessa.seek(Number(e.target.value));
    }
  });
  $("ctrl-instrument").addEventListener("change", async (e) => {
    if (!state.spessa) return;
    const prog = Number(e.target.value);
    const wasPlaying = state.spessa.isPlaying;
    state.spessa.stop();
    await state.spessa.ensureSoundFont($("ctrl-soundfont").value, prog);
    if (state.lastData) {
      await state.spessa.loadPiece(state.lastData, {
        program: prog,
        drone: $("ctrl-drone").checked,
        tabla: $("ctrl-tabla").checked,
      });
      refreshClientMidiDownload(state.lastData, prog);
      if (wasPlaying) await state.spessa.play();
    }
  });
  $("ctrl-soundfont").addEventListener("change", async (e) => {
    if (!state.spessa) return;
    const preset = e.target.value;
    const wasPlaying = state.spessa.isPlaying;
    state.spessa.stop();
    await state.spessa.ensureSoundFont(preset, Number($("ctrl-instrument").value));
    if (state.lastData) {
      await state.spessa.loadPiece(state.lastData, {
        program: Number($("ctrl-instrument").value),
        drone: $("ctrl-drone").checked,
        tabla: $("ctrl-tabla").checked,
      });
      if (wasPlaying) await state.spessa.play();
    }
  });
  $("ctrl-drone").addEventListener("change", (e) => {
    $("ctrl-drone-vol").disabled = !e.target.checked;
    if (state.spessa) state.spessa.setDroneEnabled(e.target.checked);
  });
  $("ctrl-drone-vol").addEventListener("input", (e) => {
    const pct = Math.max(0, Math.min(100, Number(e.target.value) || 0));
    $("val-drone-vol").textContent = `${pct}%`;
    try { localStorage.setItem("iml_drone_vol", String(pct)); } catch {}
    if (state.spessa) state.spessa.setDroneVolume(pct / 100);
  });
  $("ctrl-tabla").addEventListener("change", (e) => {
    $("ctrl-tabla-vol").disabled = !e.target.checked;
    if (state.spessa) state.spessa.setTablaEnabled(e.target.checked);
  });
  $("ctrl-tabla-vol").addEventListener("input", (e) => {
    const pct = Math.max(0, Math.min(100, Number(e.target.value) || 0));
    $("val-tabla-vol").textContent = `${pct}%`;
    try { localStorage.setItem("iml_tabla_vol", String(pct)); } catch {}
    if (state.spessa) state.spessa.setTablaVolume(pct / 100);
  });
  $("btn-load-sf").addEventListener("click", () => $("input-local-sf").click());
  $("input-local-sf").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file || !state.spessa) return;
    try {
      await state.spessa.loadLocalSoundFont(file);
    } catch (err) {
      showError(`Failed to load SoundFont: ${err.message}`);
    }
  });

  // Client-side WAV export on click
  $("dl-wav").addEventListener("click", async (e) => {
    if (!state.lastData) return;
    e.preventDefault();
    if (!state.spessa) return;
    const link = $("dl-wav");
    const origText = link.textContent;
    link.textContent = "⏳ Rendering WAV...";
    try {
      state.spessa.includeDrone = $("ctrl-drone").checked;
      state.spessa.includeTabla = $("ctrl-tabla").checked;
      const blob = await state.spessa.exportWavBlob();
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const m = state.lastMeta || { raga: "raga", tala: "tala", seed: "0" };
      const instTag = ({ 24: "nylon", 25: "steel", 26: "jazz", 104: "sitar" })[state.spessa.program] || `gm${state.spessa.program}`;
      a.href = url;
      a.download = `improv_${m.raga}_${m.tala}_${instTag}_seed${m.seed}.wav`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (err) {
      showError(`WAV export failed: ${err.message}`);
    } finally {
      link.textContent = origText;
    }
  });

  // Tradition tabs
  document.querySelectorAll(".trad-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const trad = btn.dataset.tradition;
      if (trad === state.tradition) return;
      state.tradition = trad;
      document.querySelectorAll(".trad-btn").forEach((b) => {
        const active = b.dataset.tradition === trad;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      renderSidebar();
      renderSelectionDetails();
    });
  });

  // Range controls
  $("ctrl-cycles").addEventListener("input", (e) => {
    $("val-cycles").textContent = e.target.value;
  });
  $("ctrl-bpm").addEventListener("input", (e) => {
    $("val-bpm").textContent = e.target.value;
  });
  $("ctrl-density").addEventListener("input", (e) => {
    $("val-density").textContent = Number(e.target.value).toFixed(2);
  });
  $("ctrl-adventure").addEventListener("input", (e) => {
    $("val-adventure").textContent = Number(e.target.value).toFixed(2);
  });

  // Random seed
  $("btn-random-seed").addEventListener("click", () => {
    $("ctrl-seed").value = String(Math.floor(1 + Math.random() * 999999));
  });

  // Generate button
  $("btn-generate").addEventListener("click", generatePiece);

  // Preview tala button
  $("btn-preview-tala").addEventListener("click", previewTala);

  // View tabs (Live Swar Flow vs Live Note Flow vs Guitar Tablature vs Cycle Text Grid)
  document.querySelectorAll(".view-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const view = tab.dataset.view;
      document.querySelectorAll(".view-tab").forEach((t) =>
        t.classList.toggle("active", t.dataset.view === view)
      );
      $("view-flow").classList.toggle("hidden", view !== "flow");
      $("view-notes").classList.toggle("hidden", view !== "notes");
      $("view-tab").classList.toggle("hidden", view !== "tab");
      $("view-grid").classList.toggle("hidden", view !== "grid");
    });
  });

  // Copy & Download ASCII guitar tab
  $("btn-copy-tab").addEventListener("click", async () => {
    if (!state.tabText) return;
    try {
      await navigator.clipboard.writeText(state.tabText);
      const btn = $("btn-copy-tab");
      btn.textContent = t("copiedTab");
      setTimeout(() => { btn.textContent = t("copyTab"); }, 1500);
    } catch {
      showError("Clipboard copy failed in this browser context.");
    }
  });

  $("btn-download-tab").addEventListener("click", () => {
    if (!state.tabText) return;
    const m = state.lastMeta || { raga: "raga", tala: "tala", seed: "tab" };
    const blob = new Blob([state.tabText], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `guitar_tab_${m.raga}_${m.tala}_seed${m.seed}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });
}

function getActiveRaga() {
  const list = state.catalog[state.tradition].ragas;
  const key = state.selectedRaga[state.tradition];
  return list.find((r) => r.key === key) || list[0];
}

function getActiveTala() {
  const list = state.catalog[state.tradition].talas;
  const key = state.selectedTala[state.tradition];
  return list.find((t) => t.key === key) || list[0];
}

function renderSidebar() {
  const data = state.catalog[state.tradition];
  const activeRagaKey = state.selectedRaga[state.tradition];
  const activeTalaKey = state.selectedTala[state.tradition];

  $("raga-count").textContent = String(data.ragas.length);
  $("tala-count").textContent = String(data.talas.length);

  const ragaList = $("raga-list");
  ragaList.innerHTML = "";
  data.ragas.forEach((r) => {
    const li = document.createElement("li");
    li.className = "catalog-item" + (r.key === activeRagaKey ? " active" : "");
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", String(r.key === activeRagaKey));
    const sub = state.tradition === "hindustani"
      ? `${r.thaat} · ${r.prahar}`
      : `${r.classification}`;
    li.innerHTML = `
      <div class="catalog-item-name">${escapeHtml(ragaDisplayName(r))}</div>
      <div class="catalog-item-sub">${escapeHtml(sub)}</div>
    `;
    li.addEventListener("click", () => {
      state.selectedRaga[state.tradition] = r.key;
      renderSidebar();
      renderSelectionDetails();
    });
    ragaList.appendChild(li);
  });

  const talaList = $("tala-list");
  talaList.innerHTML = "";
  data.talas.forEach((t) => {
    const li = document.createElement("li");
    li.className = "catalog-item" + (t.key === activeTalaKey ? " active" : "");
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", String(t.key === activeTalaKey));
    li.innerHTML = `
      <div class="catalog-item-name">${escapeHtml(talaDisplayName(t))}</div>
      <div class="catalog-item-sub">${t.beats} ${escapeHtml(beatUnitLabel(t.beat_label))} · ${escapeHtml(t.structure)}</div>
    `;
    li.addEventListener("click", () => {
      state.selectedTala[state.tradition] = t.key;
      renderSidebar();
      renderSelectionDetails();
    });
    talaList.appendChild(li);
  });
}

function renderSelectionDetails() {
  const raga = getActiveRaga();
  const tala = getActiveTala();
  const isHind = state.tradition === "hindustani";
  const rName = ragaDisplayName(raga);
  const tName = talaDisplayName(tala);
  const bUnit = beatUnitLabel(tala.beat_label);

  $("active-tradition-badge").textContent = isHind ? t("badgeNorth") : t("badgeSouth");
  $("active-tala-badge").textContent = `${tName} · ${tala.beats} ${bUnit}`;
  $("active-raga-name").textContent = rName;
  $("active-raga-meta").textContent = isHind
    ? t("thaatMeta", { thaat: raga.thaat, prahar: raga.prahar })
    : `${raga.classification}`;

  $("raga-vadi-tag").textContent = isHind
    ? t("vadiTag", { vadi: raga.vadi, samvadi: raga.samvadi })
    : t("jeevaTag", { swaras: (raga.jeeva_swaras || []).join(", ") });

  $("label-arohana").textContent = isHind ? t("arohana") : t("arohanam");
  $("label-avarohana").textContent = isHind ? t("avarohana") : t("avarohanam");
  $("label-pakad").textContent = isHind ? t("pakadLabel") : t("sancharaLabel");

  renderChips($("raga-arohana"), raga.arohana, "swar-chip");
  renderChips($("raga-avarohana"), raga.avarohana, "swar-chip");
  renderChips($("raga-pakad"), raga.pakad, "swar-chip");
  $("raga-rasa").textContent = raga.rasa || "";

  $("tala-card-title").textContent = tName;
  $("tala-structure").textContent = `${tala.beats} ${bUnit} (${tala.structure})`;
  $("tala-default-bpm").textContent = t("typicalBpm", { bpm: tala.default_bpm });
  $("tala-pattern-label").textContent = isHind ? t("thekaLabel") : t("konnakolLabel");
  renderChips($("tala-pattern"), (tala.pattern || []).slice(0, 32), "bol-chip");
  $("tala-notes").textContent = tala.notes || "";
}

function renderChips(container, items, cls) {
  container.innerHTML = "";
  (items || []).forEach((item) => {
    const span = document.createElement("span");
    span.className = cls;
    span.textContent = item;
    container.appendChild(span);
  });
}

function clearClientBlobUrls() {
  for (const u of state.clientBlobUrls) {
    try { URL.revokeObjectURL(u); } catch {}
  }
  state.clientBlobUrls = [];
}

function refreshClientMidiDownload(data, program) {
  const midiBytes = window.IMLComposer.writeMidiBytes(data.events, {
    bpm: data.bpm,
    program,
    playbackStrum: false,
  });
  const midBlob = new Blob([midiBytes], { type: "audio/midi" });
  const midUrl = URL.createObjectURL(midBlob);
  state.clientBlobUrls.push(midUrl);
  $("dl-mid").href = midUrl;
  $("dl-mid").download = `improv_${data.raga}_${data.tala}_seed${data.seed}.mid`;
}

async function generatePiece() {
  const raga = getActiveRaga();
  const tala = getActiveTala();

  hideError();
  if (state.spessa) state.spessa.stop();

  const rawSeed = $("ctrl-seed").value.trim();
  const payload = {
    tradition: state.tradition,
    raga: raga.key,
    tala: tala.key,
    cycles: Number($("ctrl-cycles").value),
    bpm: Number($("ctrl-bpm").value),
    sa: $("ctrl-sa").value,
    density: Number($("ctrl-density").value),
    adventure: Number($("ctrl-adventure").value),
    seed: rawSeed === "" || rawSeed.toLowerCase() === "random" ? "random" : Number(rawSeed),
    drone: $("ctrl-drone").checked,
    tabla: $("ctrl-tabla").checked,
    chords: $("ctrl-chords").checked,
  };

  try {
    clearClientBlobUrls();
    const data = window.IMLComposer.generateImprovisation(payload, state.catalog);
    state.events = data.events || [];
    state.tabText = (data.guitar_tab && data.guitar_tab.text) || "";
    state.lastData = data;
    state.lastMeta = { raga: data.raga, tala: data.tala, seed: data.seed };
    state.activeNoteIdx = -1;

    $("ctrl-seed").value = String(data.seed);

    const prog = Number($("ctrl-instrument").value);
    if (state.spessa) {
      await state.spessa.loadPiece(data, {
        program: prog,
        drone: payload.drone,
        tabla: payload.tabla,
      });
    }

    // Wire instant client-side MIDI, MusicXML, and WAV downloads
    refreshClientMidiDownload(data, prog);
    const xmlStr = window.IMLComposer.writeMusicXmlString(data.events, {
      bpm: data.bpm,
      grouping: data.grouping,
      title: `${data.raga_name} - improvisation in ${data.tala_name}`,
    });
    const xmlUrl = URL.createObjectURL(new Blob([xmlStr], { type: "application/vnd.recordare.musicxml+xml" }));
    state.clientBlobUrls.push(xmlUrl);
    $("dl-xml").href = xmlUrl;
    $("dl-xml").download = `improv_${data.raga}_${data.tala}_seed${data.seed}.musicxml`;
    $("dl-wav").href = "#export-wav";
    $("download-links").classList.remove("hidden");

    renderPieceStats(data);
    renderLiveFlow($("view-flow"), state.events, "swar", data.sa);
    renderLiveFlow($("view-notes"), state.events, "western", data.sa);
    renderGuitarTab(data.guitar_tab);
    $("view-grid").textContent = data.notation || "";

    $("empty-state").classList.add("hidden");
    $("loading-state").classList.add("hidden");
    $("result-state").classList.remove("hidden");
  } catch (err) {
    showError(`Generation failed: ${err.message}`);
  }
}

function renderPieceStats(data) {
  const statItems = [
    { label: t("statDuration", { val: data.duration_sec }), cls: "" },
    { label: t("statNotes", { val: data.note_count }), cls: "" },
    ...(data.chord_count > 0 ? [{ label: t("statChords", { val: data.chord_count }), cls: "chord-stat" }] : []),
    { label: t("statAccents", { val: data.accent_count }), cls: "" },
    { label: t("statBpm", { val: data.bpm }), cls: "" },
    { label: t("statSeed", { val: data.seed }), cls: "" },
    { label: "⚡ Browser JS", cls: "cached" },
  ];
  $("piece-stats").innerHTML = statItems
    .map((s) => `<span class="stat-chip ${s.cls}">${escapeHtml(s.label)}</span>`)
    .join("");
}

function renderLiveFlow(container, events, mode, saLabel) {
  container.innerHTML = "";
  if (!events.length) return;

  const isWestern = mode === "western";
  const hasChords = events.some((e) => e.type === "chord");

  // Helpful subtle legend bar for Western Note Flow / Chords
  if (isWestern || hasChords) {
    const legend = document.createElement("div");
    legend.className = "flow-legend";
    const parts = [];
    if (isWestern) {
      parts.push(t("legendWestern", { sa: saLabel || $("ctrl-sa").value }));
    } else {
      parts.push(t("legendSwar"));
    }
    parts.push(t("legendSlide"));
    if (hasChords) {
      parts.push(t("legendRagaChord"));
      parts.push(t("legendOutsideChord"));
    }
    legend.textContent = parts.join("  ·  ");
    container.appendChild(legend);
  }

  // Group consecutive events by section
  const groups = [];
  events.forEach((ev, idx) => {
    const last = groups[groups.length - 1];
    if (!last || last.section !== ev.section) {
      groups.push({ section: ev.section, items: [{ ev, idx }] });
    } else {
      last.items.push({ ev, idx });
    }
  });

  groups.forEach((g) => {
    const box = document.createElement("div");
    box.className = "section-group";
    const label = document.createElement("div");
    label.className = "section-group-label";
    label.textContent = sectionDisplayName(g.section);
    box.appendChild(label);

    const pills = document.createElement("div");
    pills.className = "note-pills";
    g.items.forEach(({ ev, idx }) => {
      const isChord = ev.type === "chord";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className =
        "note-pill" +
        (ev.accent ? " accented" : "") +
        (isChord ? " chord-pill" : "") +
        (isChord && ev.outside_raga ? " outside-chord" : "");
      btn.dataset.idx = String(idx);

      if (isChord) {
        const icon = ev.outside_raga ? "✦" : "♫";
        if (isWestern) {
          btn.textContent = `${icon} ${ev.chord_name || ev.note_name}`;
        } else {
          btn.textContent = `${icon} ${ev.chord_name || ev.swar}`;
          if (ev.swar) {
            const sub = document.createElement("span");
            sub.className = "chord-swar-sub";
            sub.textContent = `(${ev.swar})`;
            btn.appendChild(document.createTextNode(" "));
            btn.appendChild(sub);
          }
        }
        const notesStr = (ev.chord_notes || []).join(" ");
        const swarsStr = (ev.chord_swars || []).join(" ");
        const fretsStr = (ev.chord_frets || [])
          .map((f) => `${f.string_name}:${f.fret}`)
          .join(" ");
        const flavor = ev.outside_raga ? "Shakti color (outside raga)" : `In-raga ${ev.chord_role || "chord"}`;
        btn.title = `${ev.chord_name} [${notesStr}] (${swarsStr}) · ${flavor} · ${ev.start_sec.toFixed(2)}s${fretsStr ? " · Frets " + fretsStr : ""}`;
      } else {
        const display = isWestern ? (ev.note_name || ev.swar) : ev.swar;
        btn.textContent = (ev.slide ? "~" : "") + display;
        const alt = isWestern ? `Swar ${ev.swar}` : `Note ${ev.note_name || ""}`;
        const fretInfo = ev.string_name !== undefined
          ? ` · String ${ev.string_num} (${ev.string_name}) fret ${ev.fret}`
          : "";
        btn.title = `${display} (${alt}) at ${ev.start_sec.toFixed(2)}s (${ev.section})${fretInfo}`;
      }

      btn.addEventListener("click", () => {
        if (state.spessa) {
          state.spessa.seek(ev.start_sec);
        }
      });
      pills.appendChild(btn);
    });
    box.appendChild(pills);
    container.appendChild(box);
  });
}

function syncPlayingTime(t) {
  const evs = state.events;
  if (!evs.length) return;

  let found = -1;
  for (let i = 0; i < evs.length; i++) {
    if (t >= evs[i].start_sec && t < evs[i].start_sec + evs[i].dur_sec) {
      found = i;
      break;
    }
  }
  if (found !== state.activeNoteIdx) {
    highlightNote(found);
  }
}

function renderGuitarTab(guitarTab) {
  const pre = $("tab-pre");
  if (!guitarTab || !guitarTab.text) {
    pre.textContent = "";
    return;
  }
  $("tab-tuning-label").textContent = t("tuningLabel", { tuning: guitarTab.tuning_label });
  pre.textContent = guitarTab.text;
}

function highlightNote(idx) {
  if (state.activeNoteIdx >= 0) {
    document
      .querySelectorAll(`.note-pill[data-idx="${state.activeNoteIdx}"]`)
      .forEach((prev) => prev.classList.remove("playing"));
  }
  state.activeNoteIdx = idx;
  if (idx >= 0) {
    document
      .querySelectorAll(`.note-pill[data-idx="${idx}"]`)
      .forEach((curr) => {
        curr.classList.add("playing");
        if (curr.offsetParent !== null) {
          curr.scrollIntoView({ block: "nearest", behavior: "smooth" });
        }
      });
  }
}

async function previewTala() {
  const tala = getActiveTala();
  const btn = $("btn-preview-tala");
  hideError();

  if (!state.spessa) return;
  btn.disabled = true;
  btn.textContent = "▶ Playing...";
  try {
    const bpm = Number($("ctrl-bpm").value) || tala.default_bpm || 90;
    const saHz = window.IMLComposer.parseRootHz($("ctrl-sa").value || "D3");
    const saMidi = Math.round(69 + 12 * Math.log2(saHz / 440.0));
    const durSec = await state.spessa.previewTala(tala, state.tradition, bpm, saMidi);
    setTimeout(() => {
      btn.disabled = false;
      btn.textContent = t("previewTala");
    }, Math.min(18000, Math.max(800, Math.round(durSec * 1000))));
  } catch (err) {
    showError(err.message);
    btn.disabled = false;
    btn.textContent = t("previewTala");
  }
}

function showError(msg) {
  const el = $("error-banner");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function hideError() {
  $("error-banner").classList.add("hidden");
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

document.addEventListener("DOMContentLoaded", init);
