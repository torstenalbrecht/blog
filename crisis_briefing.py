#!/usr/bin/env python3
"""
crisis_briefing.py
------------------
Aggregiert humanitäre Krisen-RSS-Feeds und erzeugt ein tägliches
Markdown-Briefing, das direkt in einen Static Blog Generator passt.

Verwendung:
    python3 crisis_briefing.py
    python3 crisis_briefing.py --output ~/blog/posts/
    python3 crisis_briefing.py --dry-run       # gibt Markdown auf stdout aus
    python3 crisis_briefing.py --topic sudan   # filtert nach Thema/Region
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from textwrap import shorten
from urllib.request import urlopen, Request
from urllib.error import URLError
from xml.etree import ElementTree as ET

# ---------------------------------------------------------------------------
# Quellen-Konfiguration
# ---------------------------------------------------------------------------

FEEDS = [
    # Primärquellen (UN / Hilfsorganisationen)
    {
        "name": "ReliefWeb",
        "url": "https://reliefweb.int/updates/rss.xml",
        "tags": ["un", "lageberichte"],
        "language": "en",
    },
    {
        "name": "Al Jazeera – Humanitarian",
        # Al Jazeera hat verlässliche RSS-Feeds, starke Krisenberichterstattung
        "url": "https://www.aljazeera.com/xml/rss/all.xml",
        "tags": ["nachrichten", "humanitär"],
        "language": "en",
    },
    {
        "name": "The New Humanitarian",
        # Ehemals IRIN – führendes Fachmedium für humanitäre Krisen
        "url": "https://www.thenewhumanitarian.org/rss.xml",
        "tags": ["analyse", "humanitär"],
        "language": "en",
    },
    {
        "name": "ICRC (Rotes Kreuz)",
        # ICRC betreibt nach wie vor einen RSS-Feed
        "url": "https://www.icrc.org/en/rss-all-latest-news",
        "tags": ["nothilfe", "humanitäres-recht"],
        "language": "en",
    },
    {
        "name": "UN OCHA (ReliefWeb Disasters)",
        # Zweiter ReliefWeb-Feed, speziell Disasters/Emergencies
        "url": "https://reliefweb.int/disasters/rss.xml",
        "tags": ["un", "katastrophen"],
        "language": "en",
    },
    # Deutschsprachige Quellen
    {
        "name": "tagesschau – Ausland",
        # Korrekter aktueller Feed (ohne trailing slash, ohne rss2_ausland)
        "url": "https://www.tagesschau.de/ausland/index~rss2.xml",
        "tags": ["nachrichten", "de"],
        "language": "de",
    },
    {
        "name": "tagesschau – Afrika",
        "url": "https://www.tagesschau.de/ausland/afrika/index~rss2.xml",
        "tags": ["nachrichten", "de", "afrika"],
        "language": "de",
    },
    {
        "name": "Spiegel – Ausland",
        "url": "https://www.spiegel.de/ausland/index.rss",
        "tags": ["nachrichten", "de"],
        "language": "de",
    },
    {
        "name": "Süddeutsche Zeitung – Außenpolitik",
        "url": "https://rss.sueddeutsche.de/rss/Politik",
        "tags": ["nachrichten", "de"],
        "language": "de",
    },
    # UN Peacekeeping / Sicherheitsrat
    {
        "name": "UN Peacekeeping",
        "url": "https://peacekeeping.un.org/en/rss.xml",
        "tags": ["un", "frieden"],
        "language": "en",
    },
]

# Thematische Rotations-Regeln (Wochentag → Schwerpunkt)
WEEKLY_FOCUS = {
    0: {"label": "Sudan & Ostafrika",    "keywords": ["sudan", "somalia", "äthiopien", "ethiopia", "somalia", "south sudan", "südsudan"]},
    1: {"label": "Naher Osten",          "keywords": ["gaza", "syrien", "syria", "jemen", "yemen", "libanon", "lebanon", "palästina"]},
    2: {"label": "Vergessene Krisen",    "keywords": ["kongo", "drc", "congo", "zentralafrika", "burkina", "mali", "chad", "tschad"]},
    3: {"label": "Myanmar & Asien",      "keywords": ["myanmar", "burma", "afghanistan", "rohingya", "bangladesch"]},
    4: {"label": "Finanzierung & Politik", "keywords": ["usaid", "funding", "finanzierung", "hilfskürzung", "humanitarian aid"]},
    5: {"label": "Hintergrund",          "keywords": []},  # Samstag: freies Thema
    6: {"label": "Wochenbilanz",         "keywords": []},  # Sonntag: Zusammenfassung
}

# Humanitäre Filter-Keywords (Items ohne diese werden herausgefiltert)
CRISIS_KEYWORDS = [
    "humanitarian", "crisis", "krise", "conflict", "konflikt",
    "displacement", "vertreibung", "famine", "hungersnot", "hunger",
    "refugees", "flüchtlinge", "aid", "hilfe", "war", "krieg",
    "ceasefire", "waffenstillstand", "casualties", "opfer",
    "sudan", "gaza", "myanmar", "afghanistan", "syrien", "jemen",
    "kongo", "somalia", "burkina", "mali", "ukraine",
]

MAX_ITEMS_PER_FEED = 5
MAX_TOTAL_ITEMS = 20
REQUEST_TIMEOUT = 15

# ---------------------------------------------------------------------------
# RSS-Abruf
# ---------------------------------------------------------------------------

NS = {
    "dc":      "http://purl.org/dc/elements/1.1/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "atom":    "http://www.w3.org/2005/Atom",
}

def fetch_feed(feed: dict) -> list[dict]:
    """Lädt einen RSS-Feed und gibt eine Liste von Item-Dicts zurück."""
    headers = {"User-Agent": "crisis-briefing-bot/1.0 (+https://nullpointer-studio.com)"}
    try:
        req = Request(feed["url"], headers=headers)
        with urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            raw = resp.read()
        root = ET.fromstring(raw)
    except (URLError, ET.ParseError) as exc:
        print(f"  ⚠  {feed['name']}: {exc}", file=sys.stderr)
        return []

    # Unterstützt RSS 2.0 und Atom
    items = root.findall(".//item") or root.findall(f".//{{{NS['atom']}}}entry")
    result = []
    for item in items[:MAX_ITEMS_PER_FEED]:
        title   = _text(item, ["title"])
        link    = _text(item, ["link", f"{{{NS['atom']}}}link"])
        summary = _text(item, [
            "description",
            f"{{{NS['content']}}}encoded",
            f"{{{NS['atom']}}}summary",
            f"{{{NS['atom']}}}content",
        ])
        pubdate = _text(item, ["pubDate", f"{{{NS['atom']}}}updated", f"{{{NS['dc']}}}date"])

        if not title:
            continue

        # Atom <link href="...">
        if not link:
            link_el = item.find(f"{{{NS['atom']}}}link")
            if link_el is not None:
                link = link_el.get("href", "")

        summary = _strip_html(summary or "")
        result.append({
            "source":  feed["name"],
            "tags":    feed["tags"],
            "title":   title.strip(),
            "link":    link.strip() if link else "",
            "summary": shorten(summary, width=280, placeholder="…"),
            "date":    pubdate or "",
            "id":      hashlib.md5((title + link).encode()).hexdigest()[:8],
        })
    return result


def _text(el: ET.Element, tags: list[str]) -> str:
    for tag in tags:
        child = el.find(tag)
        if child is not None and child.text:
            return child.text
    return ""


def _strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&[a-z]+;", " ", text)
    return re.sub(r"\s+", " ", text).strip()

# ---------------------------------------------------------------------------
# Filterung
# ---------------------------------------------------------------------------

def is_relevant(item: dict, extra_keywords: list[str] = None) -> bool:
    haystack = (item["title"] + " " + item["summary"]).lower()
    kws = CRISIS_KEYWORDS + (extra_keywords or [])
    return any(kw in haystack for kw in kws)


def filter_by_topic(items: list[dict], keywords: list[str]) -> list[dict]:
    if not keywords:
        return items
    def matches(item):
        haystack = (item["title"] + " " + item["summary"]).lower()
        return any(kw in haystack for kw in keywords)
    focused = [i for i in items if matches(i)]
    return focused if focused else items  # fallback: alle

# ---------------------------------------------------------------------------
# Markdown-Generierung
# ---------------------------------------------------------------------------

FRONTMATTER = """\
---
title: "Krisen-Briefing: {date_display}"
date: {date_iso}
tags: [humanitarian, briefing, {focus_label_slug}]
author: Toddi Albrecht
summary: "Täglicher Überblick über humanitäre Krisen weltweit – Schwerpunkt {focus_label}."
draft: true
---
"""

def build_markdown(items: list[dict], focus: dict, date: datetime, args) -> str:
    date_display = date.strftime("%d. %B %Y")
    date_iso     = date.strftime("%Y-%m-%d")
    focus_label  = focus["label"]
    focus_slug   = focus_label.lower().replace(" ", "-").replace("&", "und").replace("ä","ae").replace("ö","oe").replace("ü","ue")

    lines = []
    lines.append(FRONTMATTER.format(
        date_display=date_display,
        date_iso=date_iso,
        focus_label=focus_label,
        focus_label_slug=focus_slug,
    ))

    lines.append(f"# Krisen-Briefing {date_display}\n")
    lines.append(f"**Schwerpunkt heute:** {focus_label}\n")
    lines.append(
        f"> Täglich aggregierte Meldungen aus {len(set(i['source'] for i in items))} Quellen. "
        f"Insgesamt {len(items)} relevante Einträge.\n"
    )

    # Gruppierung nach Quelle
    by_source: dict[str, list] = {}
    for item in items:
        by_source.setdefault(item["source"], []).append(item)

    for source, sitems in by_source.items():
        lines.append(f"\n## {source}\n")
        for item in sitems:
            lines.append(f"### [{item['title']}]({item['link']})\n")
            if item["date"]:
                lines.append(f"*{item['date']}*\n")
            if item["summary"]:
                lines.append(f"{item['summary']}\n")
            lines.append("")

    lines.append("\n---\n")
    lines.append("## Weiterführende Quellen\n")
    lines.append("- [ReliefWeb](https://reliefweb.int) – UN-Lageberichte")
    lines.append("- [ACLED](https://acleddata.com) – Konfliktereignis-Daten")
    lines.append("- [FTS UNOCHA](https://fts.unocha.org) – Finanzierungsübersicht")
    lines.append("- [IPC](https://www.ipc-info.org) – Hunger-Klassifikationen")
    lines.append("- [UNHCR Data](https://data.unhcr.org) – Flüchtlingsstatistiken")
    lines.append("")
    lines.append(f"\n*Automatisch generiert am {date_display} · crisis_briefing.py*\n")

    return "\n".join(lines)

# ---------------------------------------------------------------------------
# State: bereits gesehene IDs (De-Duplikation über Tage)
# ---------------------------------------------------------------------------

STATE_FILE = Path.home() / ".crisis_briefing_seen.json"

def load_seen() -> set:
    if STATE_FILE.exists():
        try:
            return set(json.loads(STATE_FILE.read_text()))
        except Exception:
            pass
    return set()

def save_seen(seen: set):
    # Nur die letzten 500 IDs behalten
    recent = list(seen)[-500:]
    STATE_FILE.write_text(json.dumps(recent, indent=2))

# ---------------------------------------------------------------------------
# Hauptprogramm
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Tägliches Krisen-Briefing Generator")
    parser.add_argument("--output",   "-o", default=".", help="Ausgabeverzeichnis für Markdown-Dateien")
    parser.add_argument("--dry-run",  "-n", action="store_true", help="Ausgabe auf stdout, keine Datei schreiben")
    parser.add_argument("--topic",    "-t", default=None, help="Überschreibt den Wochenthemen-Filter mit eigenem Begriff")
    parser.add_argument("--no-dedup", action="store_true", help="De-Duplikation deaktivieren")
    args = parser.parse_args()

    now   = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")

    # Tages-Schwerpunkt
    weekday = now.weekday()
    focus   = WEEKLY_FOCUS[weekday]
    if args.topic:
        focus = {"label": args.topic.title(), "keywords": [args.topic.lower()]}

    print(f"🌍  crisis_briefing.py — {today}")
    print(f"📌  Schwerpunkt: {focus['label']}")
    print(f"📡  Lade {len(FEEDS)} Feeds …\n")

    seen = set() if args.no_dedup else load_seen()
    all_items: list[dict] = []

    for feed in FEEDS:
        print(f"  → {feed['name']} …", end=" ", flush=True)
        items = fetch_feed(feed)
        print(f"{len(items)} Einträge")
        all_items.extend(items)

    # Filtern: humanitäre Relevanz
    relevant = [i for i in all_items if is_relevant(i, focus["keywords"])]

    # De-Duplikation
    fresh = [i for i in relevant if i["id"] not in seen]

    # Themen-Fokus (mit Fallback auf alle)
    focused = filter_by_topic(fresh, focus["keywords"])

    # Limit
    final = focused[:MAX_TOTAL_ITEMS]

    if not final:
        print("\n⚠  Keine neuen relevanten Einträge gefunden.")
        sys.exit(0)

    print(f"\n✅  {len(final)} Einträge nach Filterung & De-Duplikation")

    markdown = build_markdown(final, focus, now, args)

    if args.dry_run:
        print("\n" + "─" * 60 + "\n")
        print(markdown)
    else:
        outdir = Path(args.output).expanduser()
        outdir.mkdir(parents=True, exist_ok=True)
        filename = outdir / f"{today}-krisen-briefing.md"
        filename.write_text(markdown, encoding="utf-8")
        print(f"\n📝  Gespeichert: {filename}")

    # IDs als gesehen markieren
    if not args.no_dedup:
        seen.update(i["id"] for i in final)
        save_seen(seen)


if __name__ == "__main__":
    main()