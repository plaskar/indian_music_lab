#!/usr/bin/env python3
"""
website/server.py — Local Backend Server for the Indian Music Lab Raga Improviser
==================================================================================
Zero external web-framework dependencies (uses Python's built-in ThreadingHTTPServer).
Imports the synthesis, improvisation, and tablature modules directly from `code/`.

Includes a bounded on-disk LRU cache (default: 200 MB / 40 pieces) so repeated
requests with the same parameters return instantly without regenerating, while
older cached files are automatically evicted so disk usage stays bounded.

Usage:
    python3 website/server.py
    python3 website/server.py --port 8000 --restart
    python3 website/server.py --port 8000 --stop
    python3 website/server.py --port 8080 --cache-max-mb 200 --cache-max-items 40
"""

import argparse
import errno
import hashlib
import json
import mimetypes
import os
import signal
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

WEBSITE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(WEBSITE_DIR)
CODE_DIR = os.path.join(PROJECT_ROOT, "code")
WEB_OUT_MUSIC = os.path.join(PROJECT_ROOT, "output", "music", "web")
WEB_OUT_SCORE = os.path.join(PROJECT_ROOT, "output", "musescore", "web")
WEB_CACHE_META = os.path.join(PROJECT_ROOT, "output", "music", "web", "_meta")

for p in (CODE_DIR, WEBSITE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import carnatic_improv as ci
import carnatic_ragas as cr
import carnatic_talas as ct
import guitar_tab as gt
import hindustani_ragas as hr
import hindustani_talas as ht
import improvised_raga as ir

# Bump whenever the JSON response schema changes so stale metadata is regenerated cleanly
CACHE_SCHEMA_VERSION = 3


# ==============================================================================
# BOUNDED ON-DISK LRU CACHE
# ==============================================================================
class DiskLRUCache:
    """
    Caches generated pieces (WAV + MusicXML + MIDI + JSON response) and tala previews
    on disk under output/{music,musescore}/web/, evicting least-recently-used entries
    whenever the item count or total byte size exceeds the configured budget.
    """

    def __init__(self, max_items=40, max_bytes=200 * 1024 * 1024):
        self.max_items = max(1, int(max_items))
        self.max_bytes = max(10 * 1024 * 1024, int(max_bytes))
        self._lock = threading.Lock()
        self._ensure_dirs()
        self.prune()

    def _ensure_dirs(self):
        for d in (WEB_OUT_MUSIC, WEB_OUT_SCORE, WEB_CACHE_META):
            os.makedirs(d, exist_ok=True)

    @staticmethod
    def _meta_path(key):
        return os.path.join(WEB_CACHE_META, f"{key}.json")

    @staticmethod
    def _file_size(path):
        try:
            return os.path.getsize(path) if path and os.path.isfile(path) else 0
        except OSError:
            return 0

    def get(self, key):
        """Return cached payload dict if all referenced files still exist, else None."""
        with self._lock:
            mpath = self._meta_path(key)
            if not os.path.isfile(mpath):
                return None
            try:
                with open(mpath, "r", encoding="utf-8") as f:
                    entry = json.load(f)
            except Exception:
                return None

            if entry.get("schema") != CACHE_SCHEMA_VERSION:
                return None

            files = entry.get("files", [])
            if not files or not all(os.path.isfile(p) for p in files):
                return None

            # Update LRU timestamp
            now = time.time()
            entry["last_access"] = now
            try:
                os.utime(mpath, (now, now))
                with open(mpath, "w", encoding="utf-8") as f:
                    json.dump(entry, f)
            except OSError:
                pass
            return entry["payload"]

    def put(self, key, files, payload):
        """Store cache metadata for `key` and enforce LRU item/size limits."""
        with self._lock:
            self._ensure_dirs()
            now = time.time()
            entry = {
                "schema": CACHE_SCHEMA_VERSION,
                "key": key,
                "files": list(files),
                "last_access": now,
                "payload": payload,
            }
            mpath = self._meta_path(key)
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(entry, f)
            self._prune_unlocked(protect_key=key)

    def stats(self):
        """Return current cached item count and total bytes on disk."""
        with self._lock:
            entries = self._scan_entries()
            total_bytes = sum(e["bytes"] for e in entries)
            return {
                "items": len(entries),
                "max_items": self.max_items,
                "size_mb": round(total_bytes / (1024 * 1024), 2),
                "max_mb": round(self.max_bytes / (1024 * 1024), 1),
            }

    def prune(self):
        with self._lock:
            self._prune_unlocked()

    def _scan_entries(self):
        self._ensure_dirs()
        entries = []
        for fname in os.listdir(WEB_CACHE_META):
            if not fname.endswith(".json"):
                continue
            mpath = os.path.join(WEB_CACHE_META, fname)
            try:
                with open(mpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                files = data.get("files", [])
                total = self._file_size(mpath) + sum(self._file_size(p) for p in files)
                entries.append({
                    "key": data.get("key", fname[:-5]),
                    "meta_path": mpath,
                    "files": files,
                    "last_access": float(data.get("last_access", os.path.getmtime(mpath))),
                    "bytes": total,
                })
            except Exception:
                # Corrupt metadata file: clean it up
                try:
                    os.remove(mpath)
                except OSError:
                    pass
        entries.sort(key=lambda e: e["last_access"])  # oldest first
        return entries

    def _prune_unlocked(self, protect_key=None):
        entries = self._scan_entries()
        total_bytes = sum(e["bytes"] for e in entries)
        count = len(entries)

        for e in entries:
            if count <= self.max_items and total_bytes <= self.max_bytes:
                break
            if protect_key and e["key"] == protect_key:
                continue
            for p in e["files"] + [e["meta_path"]]:
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass
            total_bytes -= e["bytes"]
            count -= 1


CACHE = DiskLRUCache()


def _make_cache_key(prefix, params):
    raw = json.dumps(params, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def build_catalog():
    """Return structured metadata for all Hindustani and Carnatic ragas and talas."""
    h_ragas = []
    for key, r in hr.HINDUSTANI_RAGAS.items():
        h_ragas.append({
            "key": key,
            "name": r["name"],
            "tradition": "hindustani",
            "thaat": r.get("thaat", ""),
            "prahar": r.get("prahar", ""),
            "vadi": r.get("vadi", ""),
            "samvadi": r.get("samvadi", ""),
            "rasa": r.get("rasa", ""),
            "arohana": r.get("arohana", []),
            "avarohana": r.get("avarohana", []),
            "pakad": r.get("pakad", []),
        })

    h_talas = []
    for key, t in ht.HINDUSTANI_TALAS.items():
        h_talas.append({
            "key": key,
            "name": t["name"],
            "tradition": "hindustani",
            "beats": t["matras"],
            "beat_label": "matras",
            "grouping": t["vibhag"],
            "structure": " + ".join(str(v) for v in t["vibhag"]),
            "default_bpm": t.get("default_bpm", 90),
            "pattern": t.get("theka", []),
            "pattern_label": "Theka (Bols)",
            "notes": t.get("notes", ""),
        })

    c_ragas = []
    for key, r in cr.CARNATIC_RAGAS.items():
        c_ragas.append({
            "key": key,
            "name": r["name"],
            "tradition": "carnatic",
            "classification": r.get("classification", ""),
            "jeeva_swaras": r.get("jeeva_swaras", []),
            "rasa": r.get("mood", ""),
            "arohana": r.get("arohanam", []),
            "avarohana": r.get("avarohanam", []),
            "pakad": [s[0] for s in r.get("sanchara", [])],
        })

    c_talas = []
    for key, t in ct.CARNATIC_TALAS.items():
        c_talas.append({
            "key": key,
            "name": t["name"],
            "tradition": "carnatic",
            "beats": t["aksharas"],
            "beat_label": "aksharas",
            "grouping": t["grouping"],
            "structure": t.get("angas", " + ".join(str(v) for v in t["grouping"])),
            "default_bpm": t.get("default_bpm", 88),
            "pattern": t.get("konnakol", []),
            "pattern_label": "Konnakol",
            "notes": t.get("notes", ""),
        })

    return {
        "hindustani": {"ragas": h_ragas, "talas": h_talas},
        "carnatic": {"ragas": c_ragas, "talas": c_talas},
    }


CATALOG_CACHE = build_catalog()


def _safe_join(base_dir, rel_path):
    """Resolve rel_path strictly inside base_dir, or return None on traversal."""
    full = os.path.abspath(os.path.join(base_dir, rel_path))
    base = os.path.abspath(base_dir)
    if full == base or full.startswith(base + os.sep):
        return full
    return None


class ReusableHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that releases the port immediately on Ctrl+C / SIGTERM."""
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False


class MusicLabHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        # Prevent idle keep-alive browser sockets from holding threads open forever
        self.connection.settimeout(5.0)

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[indian-music-lab] {self.address_string()} - {fmt % args}\n")

    def _send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, filepath, download_name=None):
        if not filepath or not os.path.isfile(filepath):
            self._send_json({"error": "File not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype, _ = mimetypes.guess_type(filepath)
        if filepath.endswith(".musicxml"):
            ctype = "application/vnd.recordare.musicxml+xml"
        elif filepath.endswith(".mid"):
            ctype = "audio/midi"
        elif filepath.endswith(".wav"):
            ctype = "audio/wav"
        elif not ctype:
            ctype = "application/octet-stream"

        with open(filepath, "rb") as f:
            data = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1_000_000:
            raise ValueError("Invalid request body size")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path in ("/", "/main.html", "/index.html"):
            self._send_file(os.path.join(PROJECT_ROOT, "main.html"))
            return

        if path == "/api/catalog":
            self._send_json(CATALOG_CACHE)
            return

        if path == "/api/health":
            self._send_json({
                "status": "ok",
                "compute": "server-side Python (numpy/scipy)",
                "cache": CACHE.stats(),
            })
            return

        if path.startswith("/website/"):
            rel = path[len("/website/"):]
            target = _safe_join(WEBSITE_DIR, rel)
            self._send_file(target)
            return

        if path.startswith("/files/music/"):
            rel = path[len("/files/music/"):]
            if rel.startswith("_meta"):
                self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
                return
            target = _safe_join(WEB_OUT_MUSIC, rel)
            download = "download=1" in (parsed.query or "")
            self._send_file(target, download_name=os.path.basename(target) if (download and target) else None)
            return

        if path.startswith("/files/score/"):
            rel = path[len("/files/score/"):]
            target = _safe_join(WEB_OUT_SCORE, rel)
            self._send_file(target, download_name=os.path.basename(target) if target else None)
            return

        self._send_json({"error": f"Unknown route: {path}"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"Bad JSON request: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/improvise":
            self._handle_improvise(body)
            return

        if path == "/api/preview-tala":
            self._handle_preview_tala(body)
            return

        self._send_json({"error": f"Unknown POST route: {path}"}, HTTPStatus.NOT_FOUND)

    def _handle_improvise(self, body):
        try:
            tradition = str(body.get("tradition", "hindustani")).lower()
            raga = str(body.get("raga", "yaman" if tradition == "hindustani" else "kalyani")).lower()
            tala = str(body.get("tala", "teental" if tradition == "hindustani" else "adi")).lower()
            cycles = int(body.get("cycles", 6))
            bpm = round(float(body.get("bpm", 90)), 2)
            sa = str(body.get("sa", ir.DEFAULT_SA)).strip()
            density = round(float(body.get("density", 0.5)), 4)
            adventure = round(float(body.get("adventure", 0.5)), 4)
            drone = bool(body.get("drone", True))
            chords = bool(body.get("chords", True))

            raw_seed = body.get("seed", 42)
            if raw_seed in (None, "", "random"):
                import numpy as np
                seed = int(np.random.default_rng().integers(1, 1_000_000))
            else:
                seed = int(raw_seed)

            cache_params = {
                "tradition": tradition,
                "raga": raga,
                "tala": tala,
                "cycles": cycles,
                "bpm": bpm,
                "sa": sa,
                "density": density,
                "adventure": adventure,
                "drone": drone,
                "chords": chords,
                "seed": seed,
            }
            cache_key = _make_cache_key("improv", cache_params)

            cached_payload = CACHE.get(cache_key)
            if cached_payload is not None:
                resp = dict(cached_payload)
                resp["cached"] = True
                resp["cache"] = CACHE.stats()
                self._send_json(resp)
                return

            os.makedirs(WEB_OUT_MUSIC, exist_ok=True)
            os.makedirs(WEB_OUT_SCORE, exist_ok=True)

            stem = f"{cache_key}_{tradition}_{raga}_{tala}_s{seed}"
            out_wav = os.path.join(WEB_OUT_MUSIC, stem + ".wav")
            out_prefix = os.path.join(WEB_OUT_SCORE, stem)

            if tradition == "hindustani":
                res = ir.improvise_raga(
                    raga=raga, cycles=cycles, bpm=bpm, sa=sa, tala=tala,
                    seed=seed, density=density, adventure=adventure, drone=drone,
                    chords=chords, out_file=out_wav, out_prefix=out_prefix,
                )
                notation = ir.notes_to_text(res["events"], tala=tala)
                grouping = ht.HINDUSTANI_TALAS[tala]["vibhag"]
            elif tradition == "carnatic":
                res = ci.improvise_carnatic_raga(
                    raga=raga, cycles=cycles, bpm=bpm, sa=sa, tala=tala,
                    seed=seed, density=density, adventure=adventure, drone=drone,
                    chords=chords, out_file=out_wav, out_prefix=out_prefix,
                )
                notation = ci.notes_to_text_carnatic(res["events"], tala=tala)
                grouping = ct.CARNATIC_TALAS[tala]["grouping"]
            else:
                raise ValueError(f"Unsupported tradition: {tradition}")

            # Generate 6-string guitar tablature using code/guitar_tab.py
            tab_data = gt.events_to_tab_data(res["events"], grouping=grouping)
            fingerings = tab_data["fingerings"]

            wav_name = os.path.basename(res["wav"])
            xml_name = os.path.basename(res["musicxml"])
            mid_name = os.path.basename(res["midi"])

            slim_events = [
                {
                    "type": e.get("type", "note"),
                    "swar": e["swar"],
                    "note_name": e.get("note_name", e["swar"]),
                    "midi": int(e["midi"]),
                    "chord_name": e.get("chord_name"),
                    "chord_notes": e.get("chord_notes"),
                    "chord_swars": e.get("chord_swars"),
                    "chord_role": e.get("chord_role"),
                    "outside_raga": bool(e.get("outside_raga", False)),
                    "start_sec": round(e["start_sec"], 4),
                    "dur_sec": round(e["dur_sec"], 4),
                    "accent": bool(e["accent"]),
                    "section": e["section"],
                    "step": int(e["step"]),
                    "steps": int(e["steps"]),
                    "slide": bool(e.get("slide_from_hz")),
                    "string_name": fg["string_name"],
                    "string_num": fg["string_num"],
                    "fret": fg["fret"],
                    "chord_frets": fg.get("chord_notes"),
                }
                for e, fg in zip(res["events"], fingerings)
            ]

            payload = {
                "tradition": tradition,
                "raga": raga,
                "tala": tala,
                "sa": sa,
                "chords": chords,
                "seed": res["seed"],
                "bpm": res["bpm"],
                "cycles": res["cycles"],
                "note_count": res["note_count"],
                "chord_count": res.get("chord_count", 0),
                "accent_count": res["accent_count"],
                "duration_sec": res["duration_sec"],
                "grouping": grouping,
                "notation": notation,
                "guitar_tab": {
                    "tuning_label": tab_data["tuning_label"],
                    "cycles": tab_data["cycles"],
                    "text": tab_data["text"],
                },
                "events": slim_events,
                "audio_url": f"/files/music/{wav_name}",
                "wav_download_url": f"/files/music/{wav_name}?download=1",
                "musicxml_url": f"/files/score/{xml_name}",
                "midi_url": f"/files/score/{mid_name}",
                "cached": False,
            }

            CACHE.put(cache_key, [res["wav"], res["musicxml"], res["midi"]], payload)
            payload["cache"] = CACHE.stats()
            self._send_json(payload)
        except ValueError as err:
            self._send_json({"error": str(err)}, HTTPStatus.BAD_REQUEST)
        except Exception as err:
            traceback.print_exc()
            self._send_json({"error": f"Generation failed: {err}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_preview_tala(self, body):
        """Render (or serve from cache) a 2-cycle tala groove using hindustani/carnatic_talas.py."""
        try:
            tradition = str(body.get("tradition", "hindustani")).lower()
            tala = str(body.get("tala", "teental")).lower()
            bpm = round(float(body.get("bpm", 90)), 2)

            cache_key = _make_cache_key("tala", {"tradition": tradition, "tala": tala, "bpm": bpm})
            cached_payload = CACHE.get(cache_key)
            if cached_payload is not None:
                resp = dict(cached_payload)
                resp["cached"] = True
                self._send_json(resp)
                return

            os.makedirs(WEB_OUT_MUSIC, exist_ok=True)
            out_wav = os.path.join(WEB_OUT_MUSIC, f"{cache_key}_{tradition}_{tala}.wav")

            if tradition == "hindustani":
                if tala not in ht.HINDUSTANI_TALAS:
                    raise ValueError(f"Unknown Hindustani tala: {tala}")
                ht.render_tala(tala, cycles=2, bpm=bpm, add_drone=True, out_file=out_wav)
            elif tradition == "carnatic":
                if tala not in ct.CARNATIC_TALAS:
                    raise ValueError(f"Unknown Carnatic tala: {tala}")
                ct.render_tala(tala, cycles=2, bpm=bpm, add_drone=True, out_file=out_wav)
            else:
                raise ValueError(f"Unsupported tradition: {tradition}")

            payload = {
                "audio_url": f"/files/music/{os.path.basename(out_wav)}",
                "tradition": tradition,
                "tala": tala,
                "bpm": bpm,
                "cached": False,
            }
            CACHE.put(cache_key, [out_wav], payload)
            self._send_json(payload)
        except ValueError as err:
            self._send_json({"error": str(err)}, HTTPStatus.BAD_REQUEST)
        except Exception as err:
            traceback.print_exc()
            self._send_json({"error": f"Tala preview failed: {err}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def _pid_file(port):
    return os.path.join(WEB_OUT_MUSIC, f".server_{port}.pid")


def _process_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _stop_recorded_server(port):
    """Stop a previously recorded server on `port` using its PID file. Returns True if stopped."""
    pfile = _pid_file(port)
    if not os.path.isfile(pfile):
        return False
    try:
        with open(pfile, "r", encoding="utf-8") as f:
            pid = int(f.read().strip())
    except Exception:
        try:
            os.remove(pfile)
        except OSError:
            pass
        return False

    if pid == os.getpid() or not _process_alive(pid):
        try:
            os.remove(pfile)
        except OSError:
            pass
        return False

    print(f"Stopping previous server on port {port} (PID {pid})...")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        print(f"Permission denied stopping PID {pid}. Try: sudo kill -9 {pid}", file=sys.stderr)
        return False

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not _process_alive(pid):
            break
        time.sleep(0.05)
    else:
        print(f"PID {pid} did not exit after SIGTERM; sending SIGKILL...")
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        time.sleep(0.1)

    try:
        if os.path.isfile(pfile):
            os.remove(pfile)
    except OSError:
        pass
    return True


def _write_pid_file(port):
    os.makedirs(WEB_OUT_MUSIC, exist_ok=True)
    with open(_pid_file(port), "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()}\n")


def _remove_pid_file(port):
    pfile = _pid_file(port)
    try:
        if os.path.isfile(pfile):
            with open(pfile, "r", encoding="utf-8") as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(pfile)
    except OSError:
        pass


def main():
    global CACHE
    parser = argparse.ArgumentParser(description="Run the Indian Music Lab web server")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    parser.add_argument("--stop", action="store_true",
                        help="Stop the recorded server running on --port and exit")
    parser.add_argument("--restart", action="store_true",
                        help="Stop any recorded server on --port before starting a new one")
    parser.add_argument("--cache-max-mb", type=float, default=200.0,
                        help="Maximum disk cache size in MB before LRU eviction (default: 200)")
    parser.add_argument("--cache-max-items", type=int, default=40,
                        help="Maximum cached generations before LRU eviction (default: 40)")
    args = parser.parse_args()

    if args.stop:
        if _stop_recorded_server(args.port):
            print(f"Stopped server on port {args.port}.")
        else:
            print(f"No recorded server running on port {args.port}.")
        return

    if args.restart:
        _stop_recorded_server(args.port)

    CACHE = DiskLRUCache(
        max_items=args.cache_max_items,
        max_bytes=int(args.cache_max_mb * 1024 * 1024),
    )

    try:
        server = ReusableHTTPServer((args.host, args.port), MusicLabHandler)
    except OSError as err:
        if err.errno == errno.EADDRINUSE:
            print(
                f"Error: Port {args.port} is already in use on {args.host}.\n"
                f"  • If an earlier Indian Music Lab server is running, try:\n"
                f"      python3 website/server.py --port {args.port} --restart\n"
                f"  • Or inspect and stop whatever holds port {args.port}:\n"
                f"      ss -tlnp | grep {args.port}\n"
                f"      kill -9 <PID>\n"
                f"  • Or start on another port:\n"
                f"      python3 website/server.py --port {args.port + 1}",
                file=sys.stderr,
            )
            sys.exit(1)
        raise

    def _handle_sigterm(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)
    _write_pid_file(args.port)

    st = CACHE.stats()
    print(f"Indian Music Lab Web Studio running at http://{args.host}:{args.port}/ (PID {os.getpid()})")
    print(f"  Main page: {os.path.join(PROJECT_ROOT, 'main.html')}")
    print(f"  LRU Cache: {st['items']}/{st['max_items']} items, {st['size_mb']}/{st['max_mb']} MB")
    print("  Press Ctrl+C to stop.")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
    finally:
        server.server_close()
        _remove_pid_file(args.port)


if __name__ == "__main__":
    main()
