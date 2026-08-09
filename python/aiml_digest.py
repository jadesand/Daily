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

import json
import os
import re
import subprocess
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
    # News & commentary (AI-specific RSS endpoints — no keyword filter needed)
    "The Verge (AI)":        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "VentureBeat (AI)":      "https://venturebeat.com/category/ai/feed/",
    "Wired (AI)":            "https://www.wired.com/feed/tag/ai/latest/rss",
    # Research & technical blogs
    "Hugging Face Blog":     "https://huggingface.co/blog/feed.xml",
    "Google DeepMind":       "https://deepmind.google/blog/rss.xml",
    "OpenAI":                "https://openai.com/news/rss.xml",
    # General feeds — keyword-filtered (see AI_FILTER_FEEDS below)
    "MIT Technology Review": "https://www.technologyreview.com/feed/",
    "Google Research":       "http://feeds.feedburner.com/blogspot/gJZg",
    "Ars Technica":          "https://feeds.arstechnica.com/arstechnica/technology-lab",
}

# Feeds whose full stream needs AI-keyword filtering before inclusion
AI_FILTER_FEEDS = {"MIT Technology Review", "Google Research", "Ars Technica"}

AI_KEYWORDS = [
    "AI", "artificial intelligence", "machine learning", "deep learning",
    "language model", "LLM", "neural network", "GPT", "generative",
    "chatbot", "robotics", "computer vision", "NLP",
]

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


CLAUDE_BIN  = "/opt/homebrew/bin/claude"
MLX_MODEL   = "mlx-community/Qwen2.5-7B-Instruct-4bit"


def _parse_url_summary_response(text: str, items: list[dict]) -> dict:
    """Parse URL:/Summary: formatted response into {url: summary}, with fallback."""
    summaries = {}
    current_url = None
    for line in text.split("\n"):
        if line.startswith("URL: "):
            current_url = line[5:].strip()
        elif line.startswith("Summary: ") and current_url:
            summaries[current_url] = line[9:].strip()
            current_url = None
    for item in items:
        if item["url"] not in summaries:
            summaries[item["url"]] = item["desc"]
    return summaries


def _summarize_with_mlx(prompt: str) -> str:
    from mlx_lm import load, generate
    model, tokenizer = load(MLX_MODEL)
    messages = [{"role": "user", "content": prompt}]
    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return generate(model, tokenizer, prompt=text, max_tokens=1024, verbose=False)


def summarize_stories(items: list[dict]) -> dict:
    """
    Returns {url: summary_str}.
    Priority: claude CLI → MLX (local) → ANTHROPIC_API_KEY + Haiku → desc fallback.
    """
    story_list = "\n\n".join(
        f"URL: {item['url']}\nTitle: {item['title']}\nSource: {item['source']}\nDescription: {item['desc']}"
        for item in items
    )
    prompt = (
        "You are summarizing AI/ML news stories for a researcher's daily digest. "
        "For each story, write 3–5 sentences capturing the actual news — "
        "skip newsletter intros, boilerplate, and generic framing. "
        "Cover: what happened, who is involved, why it matters, and any key numbers or decisions.\n\n"
        "Format your response as:\nURL: <url>\nSummary: <text>\n\n"
        f"Stories:\n\n{story_list}"
    )

    # ── Option 1: claude CLI (uses Pro account, no separate API key needed) ──────
    if Path(CLAUDE_BIN).exists():
        print(f"  Calling claude CLI for {len(items)} summaries...", file=sys.stderr)
        try:
            result = subprocess.run(
                [CLAUDE_BIN, "-p", "--output-format", "text"],
                input=prompt,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode == 0 and result.stdout.strip():
                return _parse_url_summary_response(result.stdout, items)
            print(f"  ⚠ claude CLI failed (rc={result.returncode}): {result.stderr[:200]}", file=sys.stderr)
        except Exception as e:
            print(f"  ⚠ claude CLI error: {e}", file=sys.stderr)

    # ── Option 2: MLX local model ─────────────────────────────────────────────────
    try:
        print(f"  Calling MLX ({MLX_MODEL}) for {len(items)} summaries...", file=sys.stderr)
        response = _summarize_with_mlx(prompt)
        return _parse_url_summary_response(response, items)
    except Exception as e:
        print(f"  ⚠ MLX summarization failed: {e}", file=sys.stderr)

    # ── Option 3: Anthropic API key + Haiku ──────────────────────────────────────
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            client = anthropic.Anthropic()
            print(f"  Calling Claude Haiku for {len(items)} summaries...", file=sys.stderr)
            response = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            return _parse_url_summary_response(response.content[0].text, items)
        except Exception as e:
            print(f"  ⚠ Claude Haiku summarization failed: {e}", file=sys.stderr)

    # ── Fallback ──────────────────────────────────────────────────────────────────
    print("  ⚠ No LLM available — using description fallback", file=sys.stderr)
    return {item["url"]: item["desc"] for item in items}


def fetch_ai_news(run_date: date, max_stories: int = 8, max_per_source: int = 2) -> list[dict]:
    cache_path = date_to_path(run_date) / f"{run_date.strftime('%Y%m%d')}_aiml_items.json"

    if cache_path.exists():
        print(f"  Loaded from cache ({cache_path.name})", file=sys.stderr)
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        for item in raw:
            if item.get("pub_dt"):
                item["pub_dt"] = datetime.fromisoformat(item["pub_dt"])
        return raw

    per_source: dict[str, list[dict]] = {}
    seen = set()
    for source, url in AI_FEEDS.items():
        print(f"  [{source}] ...", file=sys.stderr)
        source_items = []
        for item in rss_items(url):
            if source in AI_FILTER_FEEDS:
                text = (item["title"] + " " + item["desc"]).lower()
                if not any(kw.lower() in text for kw in AI_KEYWORDS):
                    continue
            key = item["title"].lower()[:70]
            if key not in seen:
                seen.add(key)
                item["source"] = source
                source_items.append(item)
        source_items.sort(key=lambda x: x.get("pub_dt") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        if source_items:
            per_source[source] = source_items[:max_per_source]

    # Round-robin across sources (most recent first within each) for diversity
    all_items: list[dict] = []
    sources = list(per_source.keys())
    indices = {s: 0 for s in sources}
    while len(all_items) < max_stories:
        added = False
        for source in sources:
            idx = indices[source]
            if idx < len(per_source[source]):
                all_items.append(per_source[source][idx])
                indices[source] += 1
                added = True
                if len(all_items) >= max_stories:
                    break
        if not added:
            break

    print(f"  {len(all_items)} stories collected", file=sys.stderr)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    serializable = [
        {**item, "pub_dt": item["pub_dt"].isoformat() if item.get("pub_dt") else None}
        for item in all_items
    ]
    cache_path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  Cached to {cache_path.name}", file=sys.stderr)

    return all_items


# ── Digest builder ─────────────────────────────────────────────────────────────

def build_digest(run_date: date) -> tuple:
    """Return (markdown: str, story_count: int)."""
    lines = [f"# AI/ML News Digest — {run_date.strftime('%A, %d %B %Y')}\n"]

    news = fetch_ai_news(run_date)

    if news:
        summaries = summarize_stories(news)
        for item in news:
            lines.append(
                f"**[{item['title']}]({item['url']})** — *{item['source']}*  \n"
                f"{summaries.get(item['url'], item['desc'])}\n"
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