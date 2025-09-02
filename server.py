#!/usr/bin/env python3
"""
Tiny dev server for the Copilot Updates site.
- Serves static files from project root
- Exposes POST /api/updates to refresh data via scripts/fetch_updates.py

This is for local use. For production, run the fetcher in CI and serve static files.
"""
from __future__ import annotations
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "updates.json"
KEYWORDS_JSON = DATA_DIR / "keywords.json"
SCRIPTS_DIR = ROOT / "scripts"

app = Flask(__name__, static_folder=None)


@app.post("/api/updates")
def api_updates():
    """Trigger a refresh using fetch_updates.py and return the count + timestamp."""
    days = int(request.args.get("days", 7))
    use_graph = request.args.get("graph", "true").lower() in ("1", "true", "yes")
    include_noncopilot = request.args.get("includeNoncopilot", "false").lower() in ("1", "true", "yes")
    all_flag = request.args.get("all", "false").lower() in ("1", "true", "yes")

    py = sys.executable or "python"
    cmd = [
        py,
        str(SCRIPTS_DIR / "fetch_updates.py"),
        "--days", str(days),
        "--feeds", str(SCRIPTS_DIR / "feeds.json"),
        "--out", str(DATA_FILE),
    ]
    if use_graph:
        cmd.append("--graph")
    if include_noncopilot:
        cmd.append("--include-noncopilot")
    if all_flag:
        cmd.append("--all")

    env = os.environ.copy()
    # Allow .env to be loaded by the fetcher via python-dotenv already

    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        ok = proc.returncode == 0
        if not ok:
            return jsonify({
                "ok": False,
                "error": proc.stderr.strip() or proc.stdout.strip(),
                "code": proc.returncode,
            }), 500
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "Update timed out"}), 504

    try:
        items = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        count = len(items) if isinstance(items, list) else 0
    except Exception:
        count = 0

    return jsonify({
        "ok": True,
        "count": count,
        "updatedAt": datetime.utcnow().isoformat() + "Z",
        "graph": use_graph,
        "all": all_flag,
        "includeNoncopilot": include_noncopilot,
    })


# Static file serving
@app.get("/")
def index():
    return send_from_directory(str(ROOT), "index.html")

@app.get("/assets/<path:filename>")
def assets(filename: str):
    return send_from_directory(str(ROOT / "assets"), filename)

@app.get("/data/<path:filename>")
def data_files(filename: str):
    return send_from_directory(str(ROOT / "data"), filename)


@app.get("/api/status")
def api_status():
    """Return last modified timestamp and count for updates.json without mutating it."""
    updated_at = None
    count = 0
    try:
        if DATA_FILE.exists():
            mtime = DATA_FILE.stat().st_mtime
            from datetime import datetime, timezone
            updated_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
            try:
                items = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                count = len(items) if isinstance(items, list) else 0
            except Exception:
                count = 0
    except Exception:
        pass
    return jsonify({
        "ok": True,
        "updatedAt": updated_at,
        "count": count,
    })



# Keywords API: GET returns list, PUT replaces list
@app.get("/api/keywords")
def api_keywords():
    try:
        if KEYWORDS_JSON.exists():
            keywords = json.loads(KEYWORDS_JSON.read_text(encoding="utf-8"))
            mtime = KEYWORDS_JSON.stat().st_mtime
            from datetime import datetime, timezone
            updated_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
            return jsonify({
                "ok": True,
                "keywords": keywords,
                "count": len(keywords),
                "updatedAt": updated_at,
            })
        else:
            return jsonify({
                "ok": True,
                "keywords": [],
                "count": 0,
                "updatedAt": None,
            })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.put("/api/keywords")
def api_keywords_update():
    try:
        data = request.get_json(force=True)
        keywords = data.get("keywords")
        if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
            return jsonify({"ok": False, "error": "keywords must be a list of strings"}), 400
        # Optionally: strip whitespace and dedupe
        keywords = [k.strip() for k in keywords if k.strip()]
        KEYWORDS_JSON.write_text(json.dumps(keywords, indent=2, ensure_ascii=False), encoding="utf-8")
        return jsonify({"ok": True, "keywords": keywords, "count": len(keywords)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5500))
    app.run(host="0.0.0.0", port=port, debug=True)
