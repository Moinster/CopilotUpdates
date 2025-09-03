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
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "updates.json"
KEYWORDS_JSON = DATA_DIR / "keywords.json"
SCRIPTS_DIR = ROOT / "scripts"

app = Flask(__name__, static_folder=None)

# Load .env so Graph credentials are available when using peek
load_dotenv(str(ROOT / ".env"))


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
    by_source = {}
    try:
        if DATA_FILE.exists():
            mtime = DATA_FILE.stat().st_mtime
            from datetime import datetime, timezone
            updated_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
            try:
                items = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                if isinstance(items, list):
                    count = len(items)
                    for it in items:
                        src = it.get("source") or "unknown"
                        by_source[src] = by_source.get(src, 0) + 1
                else:
                    count = 0
            except Exception:
                count = 0
    except Exception:
        pass
    return jsonify({
        "ok": True,
        "updatedAt": updated_at,
        "count": count,
        "bySource": by_source,
    })


def _graph_get_token():
    tenant = os.environ.get("GRAPH_TENANT_ID")
    client_id = os.environ.get("GRAPH_CLIENT_ID")
    client_secret = os.environ.get("GRAPH_CLIENT_SECRET")
    if not (tenant and client_id and client_secret):
        return None, "Missing GRAPH_TENANT_ID/GRAPH_CLIENT_ID/GRAPH_CLIENT_SECRET"
    token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    data = {
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "https://graph.microsoft.com/.default",
        "grant_type": "client_credentials",
    }
    try:
        resp = requests.post(token_url, data=data, timeout=30)
        resp.raise_for_status()
        tok = resp.json().get("access_token")
        if not tok:
            return None, "Token response missing access_token"
        return tok, None
    except Exception as ex:
        return None, str(ex)


@app.get("/api/graph/peek")
def api_graph_peek():
    """Return a recent slice of Message Center items without keyword filtering for debugging.
    Query params: top (default 30), days (optional)
    """
    top = int(request.args.get("top", 30))
    days = request.args.get("days")
    try:
        top = max(1, min(top, 200))
    except Exception:
        top = 30
    token, err = _graph_get_token()
    if not token:
        return jsonify({"ok": False, "error": f"Graph auth failed: {err}"}), 400
    headers = {"Authorization": f"Bearer {token}"}
    url = f"https://graph.microsoft.com/v1.0/admin/serviceAnnouncement/messages?$top={min(top,200)}&$orderby=lastModifiedDateTime desc"
    items = []
    try:
        from dateutil import parser as dateparser
        from datetime import datetime, timedelta, timezone
        cutoff_date = None
        if days is not None:
            try:
                d = int(days)
                now = datetime.now(timezone.utc)
                cutoff_date = (now - timedelta(days=d)).date()
            except Exception:
                cutoff_date = None

        pages = 0
        while url and len(items) < top and pages < 5:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            for m in data.get("value", []):
                last_mod = m.get("lastModifiedDateTime")
                start = m.get("startDateTime")
                posted = m.get("postedDateTime")
                d_raw = last_mod or start or posted
                d_date = None
                if d_raw:
                    try:
                        d_date = dateparser.parse(d_raw).date()
                    except Exception:
                        d_date = None
                if cutoff_date is not None and d_date is not None and d_date < cutoff_date:
                    continue
                items.append({
                    "id": m.get("id"),
                    "title": m.get("title"),
                    "services": m.get("services", []),
                    "tags": m.get("tags", []),
                    "lastModifiedDateTime": last_mod,
                    "startDateTime": start,
                    "postedDateTime": posted,
                    "isMajorChange": m.get("isMajorChange"),
                    "category": m.get("category"),
                })
                if len(items) >= top:
                    break
            url = data.get("@odata.nextLink")
            pages += 1
    except Exception as ex:
        return jsonify({"ok": False, "error": f"Graph peek failed: {ex}"}), 500

    return jsonify({"ok": True, "count": len(items), "items": items})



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
