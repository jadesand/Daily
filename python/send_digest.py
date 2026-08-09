#!/usr/bin/env python3
"""
send_digest.py  ·  Email today's arXiv + AI/ML digests via Gmail SMTP
──────────────────────────────────────────────────────────────────────
Requires environment variables (set in ~/.zshrc or a secrets file):
    DIGEST_GMAIL_USER   your Gmail address
    DIGEST_GMAIL_PASS   a Gmail App Password (not your regular password)
    DIGEST_TO           recipient address (can be same as sender)

Usage:
    python3 send_digest.py              # today
    python3 send_digest.py 2026-08-07   # specific date
"""

import os
import smtplib
import sys
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

ARXIV_BASE = Path.home() / "Documents/Daily/arXiv"
AIML_BASE  = Path.home() / "Documents/Daily/AIML"


def date_to_path_arxiv(d: date) -> Path:
    return ARXIV_BASE / d.strftime("%Y") / d.strftime("%Y%m")


def date_to_path_aiml(d: date) -> Path:
    return AIML_BASE / d.strftime("%Y") / d.strftime("%Y%m")


def find_digest(base_fn: str, d: date, max_lookback: int = 4) -> tuple[Path | None, date | None]:
    """Walk back up to max_lookback days to find a digest file."""
    for i in range(max_lookback):
        day = d - timedelta(days=i)
        if base_fn == "arxiv":
            path = date_to_path_arxiv(day) / f"{day.strftime('%Y%m%d')}_arxiv_digest.md"
        else:
            path = date_to_path_aiml(day) / f"{day.strftime('%Y%m%d')}_aiml_digest.md"
        if path.exists():
            return path, day
    return None, None


def md_to_html(md: str) -> str:
    """Minimal markdown → HTML for email: headers, bold, links, line breaks."""
    import re
    lines = []
    for line in md.split("\n"):
        # ATX headers
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            level = len(m.group(1))
            lines.append(f"<h{level}>{m.group(2)}</h{level}>")
            continue
        # Horizontal rules (--- or ***)
        if re.match(r"^[-\*]{3,}\s*$", line):
            lines.append("<hr>")
            continue
        # Convert inline markdown within the line
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', line)
        line = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", line)
        # Hard line break (two trailing spaces)
        if line.endswith("  "):
            lines.append(line.rstrip() + "<br>")
        elif line.strip() == "":
            lines.append("<p>")
        else:
            lines.append(line + " ")
    return "\n".join(lines)


def build_email(run_date: date) -> tuple[str, str, str]:
    """Return (subject, plain_text, html_body)."""
    arxiv_path, arxiv_date = find_digest("arxiv", run_date)
    aiml_path,  aiml_date  = find_digest("aiml",  run_date)

    subject = f"Daily Digest — {run_date.strftime('%a %d %b %Y')}"

    sections_plain = []
    sections_html  = []

    for label, path, d in [("arXiv", arxiv_path, arxiv_date), ("AI/ML", aiml_path, aiml_date)]:
        if path:
            note = f" (from {d})" if d != run_date else ""
            content = path.read_text(encoding="utf-8")
            sections_plain.append(content)
            sections_html.append(
                f'<div style="margin-bottom:2em">{md_to_html(content)}</div>'
                f'<p style="color:#888;font-size:0.85em">Source: {path}{note}</p><hr>'
            )
        else:
            sections_plain.append(f"[No {label} digest found for {run_date}]")
            sections_html.append(f"<p><em>No {label} digest found for {run_date}.</em></p><hr>")

    plain = "\n\n" + ("=" * 60 + "\n\n").join(sections_plain)
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 800px;
          margin: auto; padding: 1em; color: #222; }}
  h1 {{ color: #1a1a2e; border-bottom: 2px solid #eee; padding-bottom: 0.3em; }}
  h2 {{ color: #2d2d6b; margin-top: 1.5em; }}
  h3 {{ color: #444; }}
  a  {{ color: #0057b8; }}
  hr {{ border: none; border-top: 1px solid #ddd; margin: 2em 0; }}
  strong {{ color: #111; }}
</style>
</head><body>
{"".join(sections_html)}
</body></html>"""

    return subject, plain, html


def send(run_date: date) -> None:
    gmail_user = os.environ.get("DIGEST_GMAIL_USER")
    gmail_pass = os.environ.get("DIGEST_GMAIL_PASS")
    to_addr    = os.environ.get("DIGEST_TO", gmail_user)

    if not gmail_user or not gmail_pass:
        print("✗ Set DIGEST_GMAIL_USER and DIGEST_GMAIL_PASS environment variables.", file=sys.stderr)
        sys.exit(1)

    subject, plain, html = build_email(run_date)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = gmail_user
    msg["To"]      = to_addr
    msg.attach(MIMEText(plain, "plain", "utf-8"))
    msg.attach(MIMEText(html,  "html",  "utf-8"))

    print(f"  Sending '{subject}' to {to_addr} ...", file=sys.stderr)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(gmail_user, gmail_pass)
        smtp.sendmail(gmail_user, to_addr, msg.as_string())
    print("✓ Email sent.", file=sys.stderr)


if __name__ == "__main__":
    run_date = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    print(f"Sending digest email for {run_date} ...", file=sys.stderr)
    send(run_date)
