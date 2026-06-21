"""
live_reload.py  —  NEXus Solution CMS
======================================
Development-only auto-reload helper.

How it works:
  1. A background thread walks the project directory every second,
     hashing every .py / .js / .css / .html file.
  2. When any hash changes it bumps a global counter (_reload_version).
  3. The browser connects to  GET /dev-reload  (Server-Sent Events).
     It receives the current version number on connect, then waits.
  4. When _reload_version changes the SSE stream pushes a new event.
  5. The tiny <script> in index.html hears the event and calls
     location.reload() — instant, silent, no manual F5 needed.

Safety:
  • The /dev-reload route returns 404 when app.debug is False,
    so it is completely invisible in production.
  • The watcher thread is daemon=True — it dies with the process.
  • No extra dependencies beyond the stdlib (uses threading + time).
"""

import os
import time
import hashlib
import threading
from flask import Response, current_app, stream_with_context

# ── Global reload counter ─────────────────────────────────────────
_reload_version = 0          # incremented on every detected change
_version_lock   = threading.Lock()

# ── Directories / extensions to watch ────────────────────────────
_WATCH_DIRS  = [".", "routes", "utils", "static/js", "static/css", "templates"]
_WATCH_EXTS  = {".py", ".js", ".css", ".html"}
_IGNORE_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv"}


def _file_hashes(base_dir: str) -> dict:
    """Return {rel_path: md5_hex} for every watched file under base_dir."""
    hashes = {}
    for watch_dir in _WATCH_DIRS:
        abs_dir = os.path.join(base_dir, watch_dir)
        if not os.path.isdir(abs_dir):
            continue
        for root, dirs, files in os.walk(abs_dir):
            # Skip ignored directories in-place so os.walk won't recurse
            dirs[:] = [d for d in dirs if d not in _IGNORE_DIRS]
            for fname in files:
                if os.path.splitext(fname)[1] not in _WATCH_EXTS:
                    continue
                fpath = os.path.join(root, fname)
                try:
                    with open(fpath, "rb") as f:
                        hashes[fpath] = hashlib.md5(f.read()).hexdigest()
                except OSError:
                    pass
    return hashes


def _watcher_thread(base_dir: str, interval: float = 1.0):
    """Background daemon: poll files and bump _reload_version on change."""
    global _reload_version
    prev = _file_hashes(base_dir)

    while True:
        time.sleep(interval)
        try:
            curr = _file_hashes(base_dir)
            if curr != prev:
                with _version_lock:
                    _reload_version += 1
                prev = curr
        except Exception:
            pass   # Never crash the watcher


def start_watcher(base_dir: str = None):
    """
    Start the file-watcher daemon thread.
    Call once from create_app() when debug mode is on.
    """
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))

    t = threading.Thread(target=_watcher_thread, args=(base_dir,), daemon=True)
    t.start()


# ── SSE route handler ─────────────────────────────────────────────

def dev_reload_stream():
    """
    Server-Sent Events endpoint.
    Returns 404 outside debug mode so it never runs in production.
    """
    if not current_app.debug:
        return Response("Not found", status=404)

    def _generate():
        # Send current version immediately so browser knows its baseline
        with _version_lock:
            sent = _reload_version
        yield f"data: {sent}\n\n"

        # Poll for changes and push new version when detected
        while True:
            time.sleep(0.5)
            with _version_lock:
                current = _reload_version
            if current != sent:
                sent = current
                yield f"data: {sent}\n\n"

    return Response(
        stream_with_context(_generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":   "no-cache",
            "X-Accel-Buffering": "no",   # Disable Nginx buffering if proxied
        },
    )