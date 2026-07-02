#!/usr/bin/env python3
"""
aiml_digest.py  ·  AI/ML news digest via RSS
─────────────────────────────────────────────
Saves to: ~/Documents/Daily/AIML/YYYY/YYYYMM/YYYYMMDD_aiml_digest.md
Index:    ~/Documents/Daily/AIML/index.md

Usage:
    python3 aiml_digest.py              # today
    python3 aiml_digest.py 2026-07-01   # specific date
"""

import re
import sys
import xml.etree.ElementTree as ET
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────────────

BASE_DIR = Path.home() / "Documents/Daily/AIML"

AI_FEEDS = {
    "MIT Technology Review": "https://www.technologyreview.com/feed/",
    "Hugging Face Blog":     "https://huggingface.co/blog/feed.xml",
    "OpenAI":                "https://openai.com/news/rss.xml",
    "Google Research":       "http://feeds.feedburner.com/blogspot/gJZg",
    "The Verge (AI)":        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
}

# ── Utilities ──────────────────────────────────────────────────────────────────

def http_get(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(
        url, headers={"User-Agent": "aiml-digest/1.0 (personal research script)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def strip_html(text: str) -> str:
    class _P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
        def handle_data(self, d):
            self.parts.append(d)
    p = _P()
    p.feed(text)
    return " ".join(p.parts)


def first_sentences(text: str, n: int = 2) -> str:
    clean = " ".join(text.split())
    parts = re.split(r"(?<=[.!?])\s+", clean)
    return " ".join(parts[:n])


def date_to_path(d: date) -> Path:
    """Return the YYYY/YYYYMM subdirectory for a given date."""
    return BASE_DIR / d.strftime("%Y") / d.strftime("%Y%m")


# ── RSS fetching ───────────────────────────────────────────────────────────────

def rss_items(url: str, max_age_days: int = 1) -> list[dict]:
    """Fetch an RSS or Atom feed and return items from the last `max_age_days` days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    try:
        xml_str = http_get(url)
    except Exception as e:
        print(f"  ⚠ {url}: {e}", file=sys.stderr)
        return []

    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as e:
        print(f"  ⚠ XML parse error ({url}): {e}", file=sys.stderr)
        return []

    items = []

    def parse_dt_rss(s: str):
        try:
            return parsedate_to_datetime(s).astimezone(timezone.utc)
        except Exception:
            return None

    def parse_dt_atom(s: str):
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
        except Exception:
            return None

    # RSS 2.0
    for item in root.findall(".//item"):
        title  = (item.findtext("title") or "").strip()
        link   = (item.findtext("link") or "").strip()
        desc   = strip_html(item.findtext("description") or "")
        pub    = item.findtext("pubDate") or ""
        pub_dt = parse_dt_rss(pub) if pub else None

        if not title or not link:
            continue
        if pub_dt and pub_dt < cutoff:
            continue

        items.append({"title": title, "url": link,
                      "desc": first_sentences(desc, 2), "pub_dt": pub_dt})

    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns):
        title   = (entry.findtext("a:title", "", ns) or "").strip()
        link_el = entry.find("a:link", ns)
        link    = link_el.get("href", "") if link_el is not None else ""
        summary = strip_html(entry.findtext("a:summary", "", ns) or "")
        updated = entry.findtext("a:updated", "", ns) or ""
        pub_dt  = parse_dt_atom(updated) if updated else None

        if not title or not link:
            continue
        if pub_dt and pub_dt < cutoff:
            continue

        items.append({"title": title, "url": link,
                      "desc": first_sentences(summary, 2), "pub_dt": pub_dt})

    return items


def fetch_ai_news(max_stories: int = 6) -> list[dict]:
    all_items, seen = [], set()
    for source, url in AI_FEEDS.items():
        print(f"  [{source}] ...", file=sys.stderr)
        for item in rss_items(url):
            key = item["title"].lower()[:70]
            if key not in seen:
                seen.add(key)
                item["source"] = source
                all_items.append(item)

    all_items.sort(key=lambda x: x.get("pub_dt") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    fetched = all_items[:max_stories]
    print(f"  {len(fetched)} stories collected", file=sys.stderr)
    return fetched


# ── Digest builder ─────────────────────────────────────────────────────────────

def build_digest(run_date: date) -> tuple:
    """Return (markdown: str, story_count: int)."""
    lines = [f"# AI/ML News Digest — {run_date.strftime('%A, %d %B %Y')}\n"]

    news = fetch_ai_news()

    if news:
        for item in news:
            lines.append(
                f"**[{item['title']}]({item['url']})** — *{item['source']}*  \n"
                f"{item['desc']}\n"
            )
    else:
        lines.append("*No recent AI/ML news fetched.*\n")

    return "\n".join(lines), len(news)


# ── File I/O ───────────────────────────────────────────────────────────────────

def save_digest(run_date: date, digest: str) -> Path:
    out_dir  = date_to_path(run_date)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{run_date.strftime('%Y%m%d')}_aiml_digest.md"
    out_file.write_text(digest, encoding="utf-8")
    return out_file


def update_index(run_date: date, story_count: int) -> None:
    index_path = BASE_DIR / "index.md"
    date_fmt   = run_date.strftime("%Y-%m-%d")
    rel_path   = date_to_path(run_date) / f"{run_date.strftime('%Y%m%d')}_aiml_digest.md"

    new_entry = (
        f"## [{date_fmt}]({rel_path.relative_to(BASE_DIR)})\n"
        f"- AI/ML news: {story_count} stories\n"
    )

    existing = index_path.read_text(encoding="utf-8") if index_path.exists() else ""

    if f"## [{date_fmt}]" in existing:
        print(f"  index.md already has an entry for {date_fmt}, skipping.", file=sys.stderr)
        return

    index_path.write_text(new_entry + "\n" + existing, encoding="utf-8")
    print(f"✓ Updated {index_path}", file=sys.stderr)


# ── Entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    run_date = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    print(f"Generating AI/ML digest for {run_date} ...", file=sys.stderr)

    digest, story_count = build_digest(run_date)
    out_file = save_digest(run_date, digest)
    print(f"✓ Saved {out_file}", file=sys.stderr)

    update_index(run_date, story_count)


if __name__ == "__main__":
    main()