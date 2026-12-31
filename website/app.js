/* Indian Music Lab — Raga & Tala Improviser Frontend */

const state = {
  catalog: null,
  tradition: "hindustani",
  selectedRaga: { hindustani: "yaman", carnatic: "kalyani" },
  selectedTala: { hindustani: "teental", carnatic: "adi" },
  events: [],
  tabText: "",
  lastMeta: null,
  activeNoteIdx: -1,
};

const $ = (id) => document.getElementById(id);

async function init() {
  bindUI();
  try {
    const [catRes, healthRes] = await Promise.all([
      fetch("/api/catalog"),
      fetch("/api/health"),
    ]);
    if (!catRes.ok) throw new Error("Failed to load catalog");
    state.catalog = await catRes.json();

    if (healthRes.ok) {
      const health = await healthRes.json();
      $("server-dot").classList.add("ok");
      updateServerStatus(health.cache);
    }
    renderSidebar();
    renderSelectionDetails();
  } catch (err) {
    $("server-dot").classList.add("err");
    $("server-status").textContent = "Backend unreachable — start website/server.py";
    showError("Could not connect to the Python backend. Start it with: python3 website/server.py");
  }
}

function bindUI() {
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

  // View tabs (Live Swar Flow vs Guitar Tablature vs Cycle Text Grid)
  document.querySelectorAll(".view-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const view = tab.dataset.view;
      document.querySelectorAll(".view-tab").forEach((t) =>
        t.classList.toggle("active", t.dataset.view === view)
      );
      $("view-flow").classList.toggle("hidden", view !== "flow");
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
      btn.textContent = "✓ Copied!";
      setTimeout(() => { btn.textContent = "📋 Copy ASCII Tab"; }, 1500);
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

  // Audio playback highlight sync
  const audio = $("improv-audio");
  audio.addEventListener("timeupdate", syncPlayingNote);
  audio.addEventListener("ended", () => highlightNote(-1));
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
      <div class="catalog-item-name">${escapeHtml(r.name)}</div>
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
      <div class="catalog-item-name">${escapeHtml(t.name)}</div>
      <div class="catalog-item-sub">${t.beats} ${t.beat_label} · ${escapeHtml(t.structure)}</div>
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

  $("active-tradition-badge").textContent = isHind ? "North · Hindustani" : "South · Carnatic";
  $("active-tala-badge").textContent = `${tala.name} · ${tala.beats} ${tala.beat_label}`;
  $("active-raga-name").textContent = raga.name;
  $("active-raga-meta").textContent = isHind
    ? `Thaat: ${raga.thaat}  •  Time: ${raga.prahar}`
    : `${raga.classification}`;

  $("raga-vadi-tag").textContent = isHind
    ? `Vadi: ${raga.vadi} · Samvadi: ${raga.samvadi}`
    : `Jeeva Swaras: ${(raga.jeeva_swaras || []).join(", ")}`;

  $("label-arohana").textContent = isHind ? "Arohana" : "Arohanam";
  $("label-avarohana").textContent = isHind ? "Avarohana" : "Avarohanam";
  $("label-pakad").textContent = isHind ? "Pakad (Signature)" : "Sanchara (Signature)";

  renderChips($("raga-arohana"), raga.arohana, "swar-chip");
  renderChips($("raga-avarohana"), raga.avarohana, "swar-chip");
  renderChips($("raga-pakad"), raga.pakad, "swar-chip");
  $("raga-rasa").textContent = raga.rasa || "";

  $("tala-card-title").textContent = tala.name;
  $("tala-structure").textContent = `${tala.beats} ${tala.beat_label} (${tala.structure})`;
  $("tala-default-bpm").textContent = `Typical ${tala.default_bpm} BPM`;
  $("tala-pattern-label").textContent = tala.pattern_label;
  renderChips($("tala-pattern"), (tala.pattern || []).slice(0, 32), "bol-chip");
  $("tala-notes").textContent = tala.notes || "";

  // Hide old tala preview when switching talas
  const talaAudio = $("tala-audio");
  talaAudio.pause();
  talaAudio.classList.add("hidden");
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

async function generatePiece() {
  const raga = getActiveRaga();
  const tala = getActiveTala();
  const btn = $("btn-generate");

  hideError();
  btn.disabled = true;
  $("empty-state").classList.add("hidden");
  $("result-state").classList.add("hidden");
  $("download-links").classList.add("hidden");
  $("loading-state").classList.remove("hidden");
  $("loading-text").textContent = `Composing ${raga.name} in ${tala.name} on Python backend...`;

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
  };

  try {
    const res = await fetch("/api/improvise", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Server error");

    state.events = data.events || [];
    state.tabText = (data.guitar_tab && data.guitar_tab.text) || "";
    state.lastMeta = { raga: data.raga, tala: data.tala, seed: data.seed };
    state.activeNoteIdx = -1;

    if (data.cache) {
      updateServerStatus(data.cache);
    }

    // Update seed box if random was used
    if (data.seed !== undefined) {
      $("ctrl-seed").value = String(data.seed);
    }

    // Audio & downloads
    const audio = $("improv-audio");
    audio.src = data.audio_url + `?t=${Date.now()}`;
    audio.load();

    $("dl-wav").href = data.wav_download_url;
    $("dl-xml").href = data.musicxml_url;
    $("dl-mid").href = data.midi_url;
    $("download-links").classList.remove("hidden");

    // Stats
    const statItems = [
      { label: `Duration: ${data.duration_sec}s`, cls: "" },
      { label: `Notes: ${data.note_count}`, cls: "" },
      { label: `Accents: ${data.accent_count}`, cls: "" },
      { label: `BPM: ${data.bpm}`, cls: "" },
      { label: `Seed: ${data.seed}`, cls: "" },
      { label: data.cached ? "⚡ Cached" : "Rendered", cls: data.cached ? "cached" : "" },
    ];
    $("piece-stats").innerHTML = statItems
      .map((s) => `<span class="stat-chip ${s.cls}">${escapeHtml(s.label)}</span>`)
      .join("");

    // Render Live Swar Flow, Guitar Tablature, and Text Grid
    renderSwarFlow(state.events);
    renderGuitarTab(data.guitar_tab);
    $("view-grid").textContent = data.notation || "";

    $("loading-state").classList.add("hidden");
    $("result-state").classList.remove("hidden");
  } catch (err) {
    $("loading-state").classList.add("hidden");
    $("empty-state").classList.remove("hidden");
    showError(err.message);
  } finally {
    btn.disabled = false;
  }
}

function renderSwarFlow(events) {
  const container = $("view-flow");
  container.innerHTML = "";
  if (!events.length) return;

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

  const audio = $("improv-audio");
  groups.forEach((g) => {
    const box = document.createElement("div");
    box.className = "section-group";
    const label = document.createElement("div");
    label.className = "section-group-label";
    label.textContent = g.section;
    box.appendChild(label);

    const pills = document.createElement("div");
    pills.className = "note-pills";
    g.items.forEach(({ ev, idx }) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "note-pill" + (ev.accent ? " accented" : "");
      btn.dataset.idx = String(idx);
      btn.textContent = (ev.slide ? "~" : "") + ev.swar;
      const fretInfo = ev.string_name !== undefined
        ? ` · String ${ev.string_num} (${ev.string_name}) fret ${ev.fret}`
        : "";
      btn.title = `${ev.swar} at ${ev.start_sec.toFixed(2)}s (${ev.section})${fretInfo}`;
      btn.addEventListener("click", () => {
        audio.currentTime = ev.start_sec;
        audio.play().catch(() => {});
      });
      pills.appendChild(btn);
    });
    box.appendChild(pills);
    container.appendChild(box);
  });
}

function syncPlayingNote() {
  const t = $("improv-audio").currentTime;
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
  $("tab-tuning-label").textContent =
    `Tuning: ${guitarTab.tuning_label} · / slide up · \\ slide down (meend) · > accent`;
  pre.textContent = guitarTab.text;
}

function updateServerStatus(cacheStats) {
  if (cacheStats) {
    $("server-status").textContent =
      `Python backend · Cache ${cacheStats.items}/${cacheStats.max_items} (${cacheStats.size_mb}/${cacheStats.max_mb} MB)`;
  } else {
    $("server-status").textContent = "Backend ready · Python (numpy/scipy)";
  }
}

function highlightNote(idx) {
  if (state.activeNoteIdx >= 0) {
    const prev = document.querySelector(`.note-pill[data-idx="${state.activeNoteIdx}"]`);
    if (prev) prev.classList.remove("playing");
  }
  state.activeNoteIdx = idx;
  if (idx >= 0) {
    const curr = document.querySelector(`.note-pill[data-idx="${idx}"]`);
    if (curr) {
      curr.classList.add("playing");
      if (curr.offsetParent !== null) {
        curr.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    }
  }
}

async function previewTala() {
  const tala = getActiveTala();
  const btn = $("btn-preview-tala");
  const audio = $("tala-audio");
  btn.disabled = true;
  btn.textContent = "Rendering...";
  hideError();
  try {
    const res = await fetch("/api/preview-tala", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tradition: state.tradition,
        tala: tala.key,
        bpm: Number($("ctrl-bpm").value),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Tala preview failed");
    audio.src = data.audio_url + `?t=${Date.now()}`;
    audio.classList.remove("hidden");
    audio.play().catch(() => {});
  } catch (err) {
    showError(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "♪ Preview Tala";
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
