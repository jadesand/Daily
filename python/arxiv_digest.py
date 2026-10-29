#!/usr/bin/env python3
"""
arxiv_digest.py  ·  arXiv paper digest for cosmology research
──────────────────────────────────────────────────────────────
Saves to: ~/Documents/Daily/arXiv/YYYY/YYYYMM/YYYYMMDD_arxiv_digest.md
Cache:    ~/Documents/Daily/arXiv/YYYY/YYYYMM/YYYYMMDD_arxiv_{category}.json
Index:    ~/Documents/Daily/arXiv/index.md

Usage:
    python3 arxiv_digest.py              # today
    python3 arxiv_digest.py 2026-07-01   # specific date

Optional AI-powered paper summaries:
    export ANTHROPIC_API_KEY=sk-ant-...
    pip install anthropic
"""

import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────────────

BASE_DIR   = Path.home() / "Documents/Daily/arXiv"
CATEGORIES = ["astro-ph.CO", "astro-ph.IM"]

CMB_KEYWORDS = [
    "CMB", "cosmic microwave background",
    "CMB-S4", "LiteBIRD", "Simons Observatory",
    "BICEP", "Keck Array",
    "Planck",
    "ACT", "Atacama Cosmology Telescope",
    "SPT", "South Pole Telescope",
    "B-mode", "E-mode polarization",
    "lensing", "delensing",
    "power spectrum", "angular power",
    "foreground removal", "component separation",
    "likelihood", "Fisher forecast",
    "primordial gravitational wave", "tensor-to-scalar",
    "spectral distortion", "y-distortion", "mu-distortion",
    "reionization", "recombination",
]

# ── Utilities ──────────────────────────────────────────────────────────────────

def http_get(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(
        url, headers={"User-Agent": "arxiv-digest/1.0 (personal research script)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def first_sentences(text: str, n: int = 2) -> str:
    clean = " ".join(text.split())
    parts = re.split(r"(?<=[.!?])\s+", clean)
    return " ".join(parts[:n])


def fmt_authors(authors: list) -> str:
    if len(authors) <= 3:
        return ", ".join(authors)
    return ", ".join(authors[:3]) + " et al."


def prev_weekday(d: date) -> date:
    """Step back one calendar day, skipping weekends."""
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def date_to_path(d: date) -> Path:
    """Return the YYYY/YYYYMM subdirectory for a given date."""
    return BASE_DIR / d.strftime("%Y") / d.strftime("%Y%m")


# ── arXiv fetching ─────────────────────────────────────────────────────────────

def arxiv_papers_from_rss(category: str) -> list[dict]:
    """
    Fetch today's announced papers via arXiv RSS.
    RSS reflects announcement date (not submission date), so Monday's feed
    includes all weekend submissions — unlike the search API.
    """
    from email.utils import parsedate_to_datetime
    url = f"https://rss.arxiv.org/rss/{category}"
    xml_str = http_get(url)
    root = ET.fromstring(xml_str)
    ns_dc = "http://purl.org/dc/elements/1.1/"
    papers = []
    for item in root.findall(".//item"):
        link  = (item.findtext("link") or "").strip()
        title = " ".join((item.findtext("title") or "").split())
        desc  = " ".join((item.findtext("description") or "").split())
        pub   = item.findtext("pubDate") or ""

        arxiv_id = link.split("/abs/")[-1] if "/abs/" in link else ""
        if not arxiv_id or not title:
            continue

        # Abstract is in <description>; strip the leading "Abstract: " if present
        abstract = desc.removeprefix("Abstract: ")

        # Authors in <dc:creator>
        creators = item.findall(f"{{{ns_dc}}}creator")
        authors  = [c.text.strip() for c in creators if c.text]

        try:
            published = parsedate_to_datetime(pub).date().isoformat() if pub else ""
        except Exception:
            published = ""

        papers.append({
            "id": arxiv_id, "title": title, "abstract": abstract,
            "authors": authors, "published": published,
            "url": f"https://arxiv.org/abs/{arxiv_id}",
        })
    return papers


def fetch_category(category: str, run_date: date) -> tuple:
    """
    Return (papers, actual_date). Checks disk cache first, then fetches via RSS.
    RSS reflects arXiv's announcement date, so Monday's feed includes all weekend
    submissions. Falls back to the previous weekday's cache if today has no papers.
    """
    safe_cat = category.replace(".", "-")
    cache_path = date_to_path(run_date) / f"{run_date.strftime('%Y%m%d')}_arxiv_{safe_cat}.json"

    if cache_path.exists():
        papers = json.loads(cache_path.read_text(encoding="utf-8"))
        print(f"  [{category}] {run_date}: loaded from disk cache ({len(papers)} papers)", file=sys.stderr)
        return papers, run_date

    try:
        papers = arxiv_papers_from_rss(category)
    except Exception as e:
        print(f"  [{category}] {run_date}: ⚠ RSS fetch error: {e}", file=sys.stderr)
        papers = []

    if papers:
        print(f"  [{category}] {run_date}: {len(papers)} papers from RSS", file=sys.stderr)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(papers, ensure_ascii=False, indent=2), encoding="utf-8")
        return papers, run_date

    # No papers today (weekend / holiday) — fall back to previous weekday cache
    prev = prev_weekday(run_date)
    prev_cache = date_to_path(prev) / f"{prev.strftime('%Y%m%d')}_arxiv_{safe_cat}.json"
    if prev_cache.exists():
        papers = json.loads(prev_cache.read_text(encoding="utf-8"))
        print(f"  [{category}] {run_date}: no RSS papers, using {prev} cache ({len(papers)} papers)", file=sys.stderr)
        return papers, prev

    print(f"  [{category}] ⚠ no papers found for {run_date} and no prior cache", file=sys.stderr)
    return [], run_date


# ── CMB relevance ──────────────────────────────────────────────────────────────

def is_cmb(paper: dict) -> bool:
    text = (paper["title"] + " " + paper["abstract"]).lower()
    for kw in CMB_KEYWORDS:
        kw_l = kw.lower()
        # Use word boundaries for short/uppercase keywords to avoid false matches
        # (e.g. "ACT" matching "interaction", "SPT" matching "spectral")
        if len(kw) <= 5 and kw.upper() == kw:
            if re.search(rf"\b{re.escape(kw_l)}\b", text):
                return True
        elif kw_l in text:
            return True
    return False


# ── Paper summarization ────────────────────────────────────────────────────────

CLAUDE_BIN  = "/opt/homebrew/bin/claude"
MLX_MODEL   = "mlx-community/Qwen2.5-7B-Instruct-4bit"


def _parse_id_summary_response(text: str, papers: list[dict]) -> dict:
    """Parse structured ID:/Field: response into {id: formatted summary}, with fallback."""
    FIELDS = ("Research question", "Motivation", "Method", "Result")
    entries: dict[str, dict[str, str]] = {}
    current_id = None
    for line in text.split("\n"):
        if line.startswith("ID: "):
            current_id = line[4:].strip()
            entries.setdefault(current_id, {})
        elif current_id:
            for field in FIELDS:
                if line.startswith(f"{field}: "):
                    entries[current_id][field] = line[len(field) + 2:].strip()
    summaries = {}
    for p in papers:
        pid = p["id"]
        fields = entries.get(pid, {})
        if fields:
            summaries[pid] = "  \n".join(
                f"**{f}:** {fields[f]}" for f in FIELDS if f in fields
            )
        else:
            summaries[pid] = first_sentences(p["abstract"], 2)
    return summaries


def _summarize_with_mlx(prompt: str) -> str:
    from mlx_lm import load, generate
    model, tokenizer = load(MLX_MODEL)
    messages = [{"role": "user", "content": prompt}]
    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return generate(model, tokenizer, prompt=text, max_tokens=2048, verbose=False)


def summarize_papers(papers: list[dict]) -> dict:
    """
    Returns {arxiv_id: summary_str}.
    Priority: claude CLI → MLX (local) → ANTHROPIC_API_KEY + Haiku → first_sentences fallback.
    """
    paper_list = "\n\n".join(
        f"ID: {p['id']}\nTitle: {p['title']}\nAbstract: {p['abstract'][:700]}"
        for p in papers
    )
    prompt = (
        "You are assisting a CMB cosmologist scanning today's arXiv papers. "
        "For each paper, fill in the four fields below — one sentence each, no more. "
        "Be specific: name instruments, datasets, techniques, or constraints where relevant. "
        "If a field is genuinely not applicable, write N/A.\n\n"
        "Format your response exactly as:\n"
        "ID: <arxiv_id>\n"
        "Research question: <one sentence>\n"
        "Motivation: <one sentence>\n"
        "Method: <one sentence>\n"
        "Result: <one sentence>\n\n"
        f"Papers:\n\n{paper_list}"
    )

    # ── Option 1: claude CLI (uses Pro account, no separate API key needed) ──────
    if Path(CLAUDE_BIN).exists():
        print(f"  Calling claude CLI for {len(papers)} summaries...", file=sys.stderr)
        try:
            result = subprocess.run(
                [CLAUDE_BIN, "-p", "--output-format", "text"],
                input=prompt,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode == 0 and result.stdout.strip():
                return _parse_id_summary_response(result.stdout, papers)
            print(f"  ⚠ claude CLI failed (rc={result.returncode}): {result.stderr[:200]}", file=sys.stderr)
        except Exception as e:
            print(f"  ⚠ claude CLI error: {e}", file=sys.stderr)

    # ── Option 2: MLX local model ─────────────────────────────────────────────────
    try:
        print(f"  Calling MLX ({MLX_MODEL}) for {len(papers)} summaries...", file=sys.stderr)
        response = _summarize_with_mlx(prompt)
        return _parse_id_summary_response(response, papers)
    except Exception as e:
        print(f"  ⚠ MLX summarization failed: {e}", file=sys.stderr)

    # ── Option 3: Anthropic API key + Haiku ──────────────────────────────────────
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            client = anthropic.Anthropic()
            print(f"  Calling Claude Haiku for {len(papers)} summaries...", file=sys.stderr)
            response = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            return _parse_id_summary_response(response.content[0].text, papers)
        except Exception as e:
            print(f"  ⚠ Claude Haiku summarization failed: {e}", file=sys.stderr)

    # ── Fallback ──────────────────────────────────────────────────────────────────
    print("  ⚠ No LLM available — using first_sentences fallback", file=sys.stderr)
    return {p["id"]: first_sentences(p["abstract"], 2) for p in papers}


# ── Digest builder ─────────────────────────────────────────────────────────────

def build_digest(run_date: date) -> tuple:
    """Return (markdown: str, metadata: dict)."""
    lines = [f"# arXiv Digest — {run_date.strftime('%A, %d %B %Y')}\n"]
    meta  = {}

    all_papers_by_cat = {}
    for i, cat in enumerate(CATEGORIES):
        if i > 0:
            time.sleep(3)
        papers, actual_date = fetch_category(cat, run_date)
        all_papers_by_cat[cat] = (papers, actual_date)

    # Collect only papers that will actually appear in the digest:
    # all CMB-relevant ones, plus up to 12 "Other" per category.
    N_OTHER_SHOW = 12
    seen_ids     = set()
    papers_to_summarize = []
    papers_to_truncate  = []
    for papers, _ in all_papers_by_cat.values():
        other_count = 0
        for p in papers:
            if p["id"] in seen_ids:
                continue
            seen_ids.add(p["id"])
            if is_cmb(p):
                papers_to_summarize.append(p)
            elif other_count < N_OTHER_SHOW:
                papers_to_summarize.append(p)
                other_count += 1
            else:
                papers_to_truncate.append(p)

    summaries = summarize_papers(papers_to_summarize)
    for p in papers_to_truncate:
        summaries[p["id"]] = first_sentences(p["abstract"], 2)

    for cat in CATEGORIES:
        papers, actual_date = all_papers_by_cat[cat]
        cmb_papers   = [p for p in papers if is_cmb(p)]
        other_papers = [p for p in papers if not is_cmb(p)]
        meta[cat]    = (len(papers), len(cmb_papers), actual_date)

        lines.append(
            f"## arXiv: {cat} — {len(papers)} papers  "
            f"*(submissions: {actual_date})*\n"
        )

        if not papers:
            lines.append("*No submissions found for this date.*\n")
            continue

        if cmb_papers:
            lines.append("### CMB-relevant ⭐\n")
            for p in cmb_papers:
                lines.append(
                    f"**[arXiv:{p['id']}]({p['url']}) — {p['title']}** ⭐  \n"
                    f"{fmt_authors(p['authors'])}.  \n"
                    f"{summaries.get(p['id'], '')}\n"
                )

        if other_papers:
            n_show = min(len(other_papers), 12)
            lines.append(f"### Other ({len(other_papers)} papers)\n")
            for p in other_papers[:n_show]:
                lines.append(
                    f"**[arXiv:{p['id']}]({p['url']}) — {p['title']}**  \n"
                    f"{fmt_authors(p['authors'])}.  \n"
                    f"{summaries.get(p['id'], '')}\n"
                )
            if len(other_papers) > n_show:
                remaining = len(other_papers) - n_show
                lines.append(
                    f"*…and {remaining} more. "
                    f"[Full listing →](https://arxiv.org/list/{cat}/recent)*\n"
                )

    return "\n".join(lines), meta


# ── File I/O ───────────────────────────────────────────────────────────────────

def save_digest(actual_dates: dict, digest: str) -> Path:
    """Save digest using the earliest actual_date among categories."""
    d = min(actual_dates.values())
    out_dir  = date_to_path(d)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{d.strftime('%Y%m%d')}_arxiv_digest.md"
    out_file.write_text(digest, encoding="utf-8")
    return out_file


def update_index(run_date: date, meta: dict) -> None:
    index_path = BASE_DIR / "index.md"

    co_n, co_cmb, co_date = meta.get("astro-ph.CO", (0, 0, run_date))
    im_n, im_cmb, im_date = meta.get("astro-ph.IM", (0, 0, run_date))

    d = min(co_date, im_date)
    rel_path = date_to_path(d) / f"{d.strftime('%Y%m%d')}_arxiv_digest.md"
    date_fmt = d.strftime("%Y-%m-%d")

    new_entry = (
        f"## [{date_fmt}]({rel_path.relative_to(BASE_DIR)})\n"
        f"- astro-ph.CO: {co_n} papers ({co_cmb} CMB-relevant ⭐)\n"
        f"- astro-ph.IM: {im_n} papers ({im_cmb} CMB-relevant ⭐)\n"
    )

    existing = index_path.read_text(encoding="utf-8") if index_path.exists() else ""

    # Skip if an entry for this date already exists
    if f"## [{date_fmt}]" in existing:
        print(f"  index.md already has an entry for {date_fmt}, skipping.", file=sys.stderr)
        return

    index_path.write_text(new_entry + "\n" + existing, encoding="utf-8")
    print(f"✓ Updated {index_path}", file=sys.stderr)


# ── Entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    from digest_logging import capture_log
    with capture_log("arxiv_digest"):
        run_date = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
        print(f"Generating arXiv digest for {run_date} ...", file=sys.stderr)

        digest, meta = build_digest(run_date)

        actual_dates = {cat: info[2] for cat, info in meta.items()}
        out_file = save_digest(actual_dates, digest)
        print(f"✓ Saved {out_file}", file=sys.stderr)

        update_index(run_date, meta)


if __name__ == "__main__":
    main()
