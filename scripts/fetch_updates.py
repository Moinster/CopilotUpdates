#!/usr/bin/env python3
"""
Fetch Copilot-related updates from:
- Microsoft 365 Message Center RSS (public RSS or sample)
- Microsoft 365 Roadmap RSS

Outputs a merged JSON file at ../data/updates.json with fields:
- date (ISO yyyy-mm-dd)
- title
- description (shortened)
- url

Filters to the last N days (default: 7) unless --all is used.

Note: Message Center scoped tenant feed via Graph requires tenant auth; here we use public RSS sources. You can augment with Graph later.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from dateutil import parser as dateparser
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT, "data", "updates.json")

# Public feeds (best-effort). These may change; adjust as needed.
# Roadmap RSS supports product/category filters via query.
ROADMAP_RSS = "https://www.microsoft.com/en-us/microsoft-365/RoadmapFeatureRSS?filters=Microsoft%20Copilot"
# Message Center public service communications RSS (generic). Not all Copilot items surface here; adjust if you have a better source.
SERVICE_COMMS_RSS = "https://status.office365.com/api/feed"
FEEDS_FILE = os.path.join(ROOT, "scripts", "feeds.json")
KEYWORDS_FILE = os.path.join(ROOT, "data", "keywords.json")

COPILOT_KEYWORDS = [
    r"copilot",
    r"co-pilot",
    r"github copilot",
    r"microsoft 365 copilot",
]
KEYWORD_RE = re.compile("|".join([rf"\b{k}\b" for k in COPILOT_KEYWORDS]), re.IGNORECASE)

# Services that should always be considered Copilot-related for Graph items
ALWAYS_INCLUDE_SERVICES = {
    "microsoft copilot (microsoft 365)",
    "microsoft 365 copilot",
}


def iso_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).date().isoformat()


def normalize_text(text: str | None, limit: int = 280) -> str:
    if not text:
        return ""
    # Strip tags (very light sanitization)
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > limit:
        return cleaned[: limit - 1].rstrip() + "…"
    return cleaned


def coerce_text(val) -> str:
    """Convert common JSON shapes to a readable string for keyword checks.
    - itemBody dict: use content
    - list/tuple: join recursively
    - dict: join stringified values
    - other: str()
    """
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, (list, tuple)):
        return " \n".join(coerce_text(v) for v in val)
    if isinstance(val, dict):
        # Graph itemBody: { contentType, content }
        if "content" in val and isinstance(val.get("content"), str):
            return val.get("content") or ""
        # Generic dict -> join values
        return " \n".join(coerce_text(v) for v in val.values())
    try:
        return str(val)
    except Exception:
        return ""


def fetch_feed(url: str) -> feedparser.FeedParserDict:
    # Use requests for reliability and set browser-like headers to avoid blocked responses
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "application/rss+xml, application/atom+xml;q=0.9, application/xml;q=0.8, "
            "text/xml;q=0.7, */*;q=0.5"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return feedparser.parse(resp.content)


def entries_to_items(entries, source_label: str, assume_copilot: bool = False):
    items = []
    for e in entries:
        # Choose a published/updated date
        dt = None
        for field in ("published", "updated", "created"):
            val = e.get(field) or e.get(field + "_parsed")
            if isinstance(val, str):
                try:
                    dt = dateparser.parse(val)
                    break
                except Exception:
                    pass
            elif val is not None and hasattr(val, "tm_year"):
                # time.struct_time
                try:
                    dt = datetime(*val[:6], tzinfo=timezone.utc)
                    break
                except Exception:
                    pass
        if not dt:
            # Fallback to now
            dt = datetime.now(timezone.utc)

        title = e.get("title", "").strip() or "Untitled"
        link = e.get("link") or e.get("id") or ""
        summary = e.get("summary") or e.get("content", [{}])[0].get("value") if e.get("content") else ""

        # Filter for Copilot by keyword in title/summary unless the feed is already Copilot-scoped
        if not assume_copilot:
            blob = f"{title}\n{summary}"
            if not KEYWORD_RE.search(blob):
                continue

        items.append({
            "date": iso_date(dt),
            "title": title,
            "description": normalize_text(summary),
            "url": link,
            "source": source_label,
        })
    return items


def merge_dedupe(items):
    # Deduplicate by (title, date) primarily; keep the first occurrence
    seen = set()
    out = []
    for it in sorted(items, key=lambda x: (x.get("date", ""), x.get("title", ""), x.get("source", "")), reverse=True):
        key = (it.get("title", ""), it.get("date", ""), it.get("source", ""))
        if key in seen:
            continue
        seen.add(key)
        # Preserve Graph metadata if present so the client can make better decisions
        out.append({k: it[k] for k in ("date", "title", "description", "url", "source", "services", "tags") if k in it})
    return out


def fetch_graph_message_center(max_items: int = 200, include_noncopilot: bool = False):
    """Optionally fetch tenant-scoped Message Center posts via Graph if env vars provided.
    Required env: GRAPH_TENANT_ID, GRAPH_CLIENT_ID, GRAPH_CLIENT_SECRET
    App permission: ServiceMessage.Read.All (admin consent)
    """
    tenant = os.environ.get("GRAPH_TENANT_ID")
    client_id = os.environ.get("GRAPH_CLIENT_ID")
    client_secret = os.environ.get("GRAPH_CLIENT_SECRET")
    if not (tenant and client_id and client_secret):
        return []

    token_url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    data = {
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "https://graph.microsoft.com/.default",
        "grant_type": "client_credentials",
    }
    try:
        tok = requests.post(token_url, data=data, timeout=30)
        tok.raise_for_status()
        access_token = tok.json().get("access_token")
        if not access_token:
            return []
    except Exception as ex:
        print(f"[warn] Graph token fetch failed: {ex}", file=sys.stderr)
        return []

    headers = {"Authorization": f"Bearer {access_token}"}
    # Order by lastModifiedDateTime to ensure we get the most recent MC items first
    url = f"https://graph.microsoft.com/v1.0/admin/serviceAnnouncement/messages?$top={max_items}&$orderby=lastModifiedDateTime%20desc"
    items = []
    try:
        pages = 0
        while url and pages < 5:  # paginate up to ~1000 items if $top=200
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            for m in data.get("value", []):
                title = m.get("title") or ""
                body_text = coerce_text(m.get("body")) or coerce_text(m.get("summary")) or coerce_text(m.get("description"))
                services = m.get("services") or []
                tags = m.get("tags") or []
                services_text = " \n".join(map(str, services)) if isinstance(services, (list, tuple)) else str(services)
                tags_text = " \n".join(map(str, tags)) if isinstance(tags, (list, tuple)) else str(tags)

                if not include_noncopilot:
                    # Relaxed rule: explicit keyword match OR any service/tag contains 'copilot'
                    # Also explicitly include if a service name is in ALWAYS_INCLUDE_SERVICES.
                    has_copilot = (
                        KEYWORD_RE.search(title or "")
                        or KEYWORD_RE.search(body_text or "")
                        or KEYWORD_RE.search(services_text or "")
                        or KEYWORD_RE.search(tags_text or "")
                        or any(isinstance(s, str) and ('copilot' in s.lower()) for s in (services or []))
                        or any(isinstance(t, str) and ('copilot' in t.lower()) for t in (tags or []))
                        or any(isinstance(s, str) and s.lower() in ALWAYS_INCLUDE_SERVICES for s in (services or []))
                    )
                    if not has_copilot:
                        continue

                dt_raw = m.get("lastModifiedDateTime") or m.get("startDateTime") or m.get("postedDateTime")
                try:
                    dt = dateparser.parse(dt_raw)
                except Exception:
                    dt = datetime.now(timezone.utc)
                # Correct Message Center deep link format
                url_msg = f"https://admin.microsoft.com/AdminPortal/home#/MessageCenter/:/messages/{m.get('id')}"
                items.append({
                    "date": iso_date(dt),
                    "title": title,
                    "description": normalize_text(body_text),
                    "url": url_msg,
                    "source": "message-center",
                    "services": services,
                    "tags": tags,
                })

            url = data.get('@odata.nextLink')
            pages += 1
    except Exception as ex:
        print(f"[warn] Graph Message Center fetch failed: {ex}", file=sys.stderr)
        return []
    return items


def main():
    # Load .env from project root if present
    load_dotenv(os.path.join(ROOT, ".env"))

    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="Look back N days (default 7)")
    ap.add_argument("--roadmap", default=ROADMAP_RSS, help="Roadmap RSS URL")
    ap.add_argument("--service", default=SERVICE_COMMS_RSS, help="Message Center/Service Comms RSS URL")
    ap.add_argument("--out", default=DATA_PATH, help="Output JSON path")
    ap.add_argument("--feeds", default=FEEDS_FILE, help="JSON file listing feeds to fetch (url,label,assumeCopilot)")
    ap.add_argument("--keywords", default=KEYWORDS_FILE, help="Text file with one keyword/phrase per line for filtering")
    ap.add_argument("--graph", action="store_true", help="Include Microsoft Graph Message Center (requires env vars and app permissions)")
    ap.add_argument("--copilot-only", action="store_true", default=True, help="Only include items matching Copilot keywords (default true)")
    ap.add_argument("--include-noncopilot", action="store_true", help="Include non-Copilot items (overrides --copilot-only)")
    ap.add_argument("--all", action="store_true", help="Do not filter by days lookback")
    args = ap.parse_args()

    # Load custom keywords if provided
    def load_keywords(path: str):
        try:
            if path and os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    terms = json.load(f)
                if isinstance(terms, list) and all(isinstance(t, str) for t in terms):
                    return terms or COPILOT_KEYWORDS
        except Exception:
            pass
        return COPILOT_KEYWORDS

    custom_terms = load_keywords(args.keywords)
    # Compile with word boundaries where sensible; keep phrases intact
    pattern_parts = []
    for t in custom_terms:
        t = re.escape(t)
        # Use word boundaries around the phrase
        pattern_parts.append(rf"\b{t}\b")
    pattern = "|".join(pattern_parts) if pattern_parts else r"\bcopilot\b"
    global KEYWORD_RE
    KEYWORD_RE = re.compile(pattern, re.IGNORECASE)

    now = datetime.now(timezone.utc)
    today_utc = now.date()
    cutoff_date = (now - timedelta(days=args.days)).date()

    all_items = []

    # Load feeds list
    feeds = []
    if args.feeds and os.path.exists(args.feeds):
        try:
            with open(args.feeds, "r", encoding="utf-8") as f:
                feeds = json.load(f)
        except Exception as ex:
            print(f"[warn] Failed to read feeds file {args.feeds}: {ex}", file=sys.stderr)

    # Fallback to defaults if feeds.json empty
    if not feeds:
        feeds = [
            {"url": args.roadmap, "label": "roadmap", "assumeCopilot": True},
            {"url": args.service, "label": "service", "assumeCopilot": False},
        ]

    for feed_info in feeds:
        url = feed_info.get("url")
        label = feed_info.get("label") or "feed"
        # Global rule: if including non-Copilot, let all entries pass; otherwise always filter by keywords
        effective_assume = True if args.include_noncopilot else False
        if not url:
            continue
        try:
            fd = fetch_feed(url)
            all_items.extend(entries_to_items(fd.entries, label, assume_copilot=effective_assume))
        except Exception as ex:
            print(f"[warn] Fetch failed for {label}: {ex}", file=sys.stderr)

    # Optional: Message Center via Graph
    if args.graph:
        mc_items = fetch_graph_message_center(include_noncopilot=args.include_noncopilot)
        all_items.extend(mc_items)

    if not args.all:
        filtered = []
        for it in all_items:
            try:
                d_date = dateparser.parse(it["date"]).date()
            except Exception:
                d_date = today_utc
            if d_date >= cutoff_date:
                filtered.append(it)
        all_items = filtered

    merged = merge_dedupe(all_items)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    print(f"Wrote {len(merged)} items to {args.out}")


if __name__ == "__main__":
    main()
