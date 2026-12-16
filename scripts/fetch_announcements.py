#!/usr/bin/env python3
"""Collect public NSE/BSE corporate-announcement RSS items into a Pages JSON file."""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

FEEDS = [
    ("NSE", "https://archives.nseindia.com/content/RSS/Online_announcements.xml"),
    ("BSE", "https://www.bseindia.com/data/xml/announcements.aspx"),
]
OUT = Path("data/announcements.json")
MAX_ITEMS = 500

def text_of(parent, names):
    for child in list(parent):
        tag = child.tag.rsplit("}", 1)[-1].lower()
        if tag in names and child.text:
            return child.text.strip()
    return ""

def clean(value):
    value = re.sub(r"<[^>]*>", " ", value or "")
    return re.sub(r"\s+", " ", value).strip()

def category_for(title, summary):
    s = (title + " " + summary).lower()
    rules = [
        ("Order / Contract", ("order", "contract", "work order", "letter of award", "loa")),
        ("Financial Results", ("financial results", "quarterly results", "audited results")),
        ("Board Meeting", ("board meeting", "meeting of board")),
        ("Investor Call", ("investor call", "earnings call", "conference call")),
        ("Insider Trading", ("insider trading", "trading window", "promoter acquisition")),
        ("Corporate Action", ("dividend", "bonus", "split", "demerger", "merger", "buyback", "rights issue")),
        ("Fund Raising", ("qip", "preferential issue", "fund raising", "fundraise", "warrant")),
    ]
    for label, words in rules:
        if any(word in s for word in words):
            return label
    return "General Announcement"

def parse_date(value):
    if not value:
        return ""
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return value

def fetch(feed_name, url):
    request = urllib.request.Request(url, headers={"User-Agent": "ScreenerGuruAnnouncementCollector/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read()
    root = ET.fromstring(raw)
    nodes = [n for n in root.iter() if n.tag.rsplit("}", 1)[-1].lower() in ("item", "entry")]
    results = []
    for node in nodes:
        title = clean(text_of(node, {"title"}))
        summary = clean(text_of(node, {"description", "summary", "content"}))
        link = text_of(node, {"link"})
        if not link:
            for child in list(node):
                if child.tag.rsplit("}", 1)[-1].lower() == "link":
                    link = child.attrib.get("href", "")
                    if link:
                        break
        pub = text_of(node, {"pubdate", "published", "updated", "date"})
        guid = text_of(node, {"guid", "id"}) or link or (feed_name + "|" + title + "|" + pub)
        if not title:
            continue
        results.append({
            "id": feed_name + ":" + guid,
            "exchange": feed_name,
            "title": title,
            "summary": summary[:1200],
            "published_at": parse_date(pub),
            "category": category_for(title, summary),
            "source_url": link if link.startswith(("http://", "https://")) else "",
        })
    return results

def main():
    collected, errors = [], []
    for name, url in FEEDS:
        try:
            items = fetch(name, url)
            collected.extend(items)
            print(f"{name}: {len(items)} items")
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            print(f"WARNING {name}: {exc}", file=sys.stderr)
    if not collected:
        raise SystemExit("No feed returned data. " + "; ".join(errors))
    old = {"items": []}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            pass
    by_id = {}
    for item in old.get("items", []) + collected:
        by_id[item["id"]] = item
    items = list(by_id.values())
    items.sort(key=lambda x: x.get("published_at", ""), reverse=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": [{"exchange": n, "url": u} for n, u in FEEDS],
        "items": items[:MAX_ITEMS],
        "note": "Exchange RSS feed items; verify important disclosures in the original exchange filing."
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {min(len(items), MAX_ITEMS)} unique announcements.")

if __name__ == "__main__":
    main()
