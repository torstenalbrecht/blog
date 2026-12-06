#!/usr/bin/env python3
"""
Blog Builder – wandelt Markdown-Posts in eine statische HTML-Website um.

Verwendung:
    python build.py                    # Baut nach site/
    python build.py --output public    # Anderes Ausgabeverzeichnis

Ordnerstruktur:
    posts/                  ← Markdown-Dateien  ODER  Ordner mit index.md
      mein-post.md          ← einfacher Post
      mit-bildern/          ← Post mit eigenen Bildern
        index.md
        foto.jpg
    images/                 ← Gemeinsame Bilder für alle Posts
    tags/                   ← Tag-Icons: python.svg, web.png, … (Dateiname = Tag-Name)
    templates/              ← HTML-Templates (base, index, post, …)
    build.py
    site/                   ← Generierte Website
"""

import re
import shutil
import argparse
import markdown
import crypto_posts
from pathlib import Path
from datetime import datetime
from email.utils import format_datetime, localtime


# ─── Konfiguration ────────────────────────────────────────────────────────────

BLOG_TITLE       = "torsten albrecht"
BLOG_DESCRIPTION = "Thoughts, projects, and more"
BLOG_AUTHOR      = "Toddi"
BLOG_EMAIL       = "mail@torstenalbrecht.com"
BLOG_URL         = "https://torstenalbrecht.com"

POSTS_DIR     = Path("posts")
IMAGES_DIR    = Path("images")
TAGS_DIR      = Path("tags")
TEMPLATES_DIR = Path("templates")
OUTPUT_DIR    = Path("site")

MD_EXTENSIONS = ["fenced_code", "tables", "toc", "codehilite"]

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".avif"}


# ─── Template-Engine (minimale {{var}}-Ersetzung) ─────────────────────────────

def load_template(name: str) -> str:
    path = TEMPLATES_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Template nicht gefunden: {path}")
    return path.read_text(encoding="utf-8")


def render(template: str, **ctx) -> str:
    """Ersetzt {{key}} durch den Wert aus ctx."""
    def replacer(m):
        key = m.group(1).strip()
        return str(ctx.get(key, m.group(0)))   # unbekannte Keys bleiben stehen
    return re.sub(r"\{\{(\w+)\}\}", replacer, template)


# ─── Frontmatter-Parser ───────────────────────────────────────────────────────

def parse_frontmatter(content: str) -> tuple[dict, str]:
    meta  = {}
    body  = content
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", content, re.DOTALL)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, _, val = line.partition(":")
                key = key.strip()
                val = val.strip()
                if val.startswith("[") and val.endswith("]"):
                    val = [v.strip().strip("'\"") for v in val[1:-1].split(",")]
                meta[key] = val
        body = content[match.end():]
    return meta, body


def parse_date(s: str) -> datetime:
    try:
        return datetime.strptime(str(s).strip(), "%Y-%m-%d")
    except ValueError:
        return datetime.min


def format_date(dt: datetime) -> str:
    months = ["Januar","Februar","März","April","Mai","Juni",
              "Juli","August","September","Oktober","November","Dezember"]
    return f"{dt.day}. {months[dt.month - 1]} {dt.year}"


# ─── Posts laden ──────────────────────────────────────────────────────────────

def normalize_tags(raw) -> list[str]:
    """Akzeptiert 'tags: [a, b]', 'tags: a, b' oder 'tags: a' und liefert eine saubere Liste."""
    if isinstance(raw, str):
        raw = raw.split(",")
    return [t.strip() for t in raw if t and t.strip()]


def load_posts() -> list[dict]:
    """
    Unterstützt zwei Formate:
      posts/slug.md          → einfacher Post, Bilder aus images/
      posts/slug/index.md    → Post-Ordner, eigene Bilder in posts/slug/
    """
    posts = []
    md_converter = markdown.Markdown(extensions=MD_EXTENSIONS)

    candidates = []
    for path in POSTS_DIR.iterdir():
        if path.is_file() and path.suffix == ".md":
            candidates.append((path.stem, path, None))          # (slug, md_file, images_dir)
        elif path.is_dir():
            index = path / "index.md"
            if index.exists():
                candidates.append((path.name, index, path))     # Post-Ordner

    for slug, md_file, post_dir in sorted(candidates):
        raw        = md_file.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw)

        if crypto_posts.is_plain_secret(meta):
            raise SystemExit(f"❌ {md_file}: 'encrypt: true' im Klartext in posts/! "
                             f"Quelle nach secret/ verschieben und mit encrypt.py verschlüsseln.")
        if meta.get("encrypted"):
            posts.append(crypto_posts.load_encrypted(slug, meta, body, parse_date, format_date, normalize_tags))
            continue

        md_converter.reset()
        html    = md_converter.convert(body)
        date_dt = parse_date(meta.get("date", ""))

        posts.append({
            "slug":     slug,
            "title":    meta.get("title", slug),
            "date_fmt": format_date(date_dt) if date_dt != datetime.min else "",
            "date_dt":  date_dt,
            "author":   meta.get("author", BLOG_AUTHOR),
            "tags":     normalize_tags(meta.get("tags", [])),
            "excerpt":  meta.get("excerpt", ""),
            "html":     html,
            "post_dir": post_dir,   # None wenn einfacher Post
        })

    posts.sort(key=lambda p: p["date_dt"], reverse=True)
    return posts


# ─── Bilder kopieren ──────────────────────────────────────────────────────────

def copy_images(output_dir: Path) -> None:
    """
    1. Globales images/ → site/images/
    2. Bilder aus Post-Ordnern → site/<slug>/
    """
    # Globale Bilder
    if IMAGES_DIR.exists():
        dest = output_dir / "images"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(IMAGES_DIR, dest)
        print(f"   ✓ images/ ({len(list(dest.iterdir()))} Dateien)")

    # Post-spezifische Bilder
    for post_dir in POSTS_DIR.iterdir():
        if not post_dir.is_dir():
            continue
        images = [f for f in post_dir.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES]
        if not images:
            continue
        dest_dir = output_dir / post_dir.name
        dest_dir.mkdir(parents=True, exist_ok=True)
        for img in images:
            shutil.copy2(img, dest_dir / img.name)
        print(f"   ✓ {post_dir.name}/ ({len(images)} Bild(er))")

    # Tag-Icons
    if TAGS_DIR.exists():
        dest = output_dir / "tags"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(TAGS_DIR, dest)
        count = len([f for f in dest.iterdir() if f.is_file()])
        print(f"   ✓ tags/ ({count} Icon(s))")


# ─── Tag-Icons: Lookup ────────────────────────────────────────────────────────

def _build_tag_icon_map() -> dict[str, str]:
    """Gibt ein Dict {tag-name: relativer-pfad} zurück, z. B. {'python': 'tags/python.svg'}"""
    if not TAGS_DIR.exists():
        return {}
    icons = {}
    for f in TAGS_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in IMAGE_SUFFIXES:
            icons[f.stem.lower()] = f"tags/{f.name}"
    return icons

# Einmalig beim Import aufgebaut, damit render-Funktionen darauf zugreifen können
_TAG_ICONS: dict[str, str] = {}

# Tag-Zähler {tag: anzahl}, wird in build() befüllt und in der Seitenleiste angezeigt
_TAG_COUNTS: dict[str, int] = {}


def count_tags(posts: list[dict]) -> dict[str, int]:
    """Zählt, in wie vielen Posts jeder Tag vorkommt (Groß-/Kleinschreibung egal)."""
    counts: dict[str, int] = {}
    for post in posts:
        for t in {t.strip().lower() for t in post["tags"] if t.strip()}:
            counts[t] = counts.get(t, 0) + 1
    # Häufigste zuerst, bei Gleichstand alphabetisch
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


# ─── HTML-Rendering ───────────────────────────────────────────────────────────

def tag_slug(tag: str) -> str:
    """'Geschichte & Politik' → 'geschichte-politik', Umlaute werden umgeschrieben."""
    t = tag.strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "tag"


def tag_url(tag: str) -> str:
    return f"tag-{tag_slug(tag)}.html"


def make_tags_html(tags: list) -> str:
    html = ""
    for t in tags:
        icon_path = _TAG_ICONS.get(t.lower())
        icon = f'<img class="tag-icon" src="{icon_path}" alt="">' if icon_path else ""
        html += f'<a class="tag" href="{tag_url(t)}">{icon}{t}</a>'
    return html


def make_sidebar_html() -> str:
    """Seitenleiste mit allen Tags und ihrer Häufigkeit."""
    if not _TAG_COUNTS:
        return ""
    rows = ""
    for tag, n in _TAG_COUNTS.items():
        icon_path = _TAG_ICONS.get(tag)
        icon = f'<img class="tag-icon" src="{icon_path}" alt="">' if icon_path else ""
        rows += (f'          <li><a href="{tag_url(tag)}">'
                 f'<span class="tag-name">{icon}{tag}</span>'
                 f'<span class="tag-count">{n}</span></a></li>\n')
    return (
        '      <aside class="sidebar">\n'
        '        <h3 class="sidebar-title">Tags</h3>\n'
        '        <ul class="tag-list">\n'
        f'{rows}'
        '        </ul>\n'
        '      </aside>')


def base_ctx() -> dict:
    """Gemeinsame Template-Variablen."""
    year       = datetime.now().year
    copy_years = f"2022\u20132026" if year >= 2026 else f"2022\u2013{year}"
    rss_url    = f"{BLOG_URL}/feed.xml" if BLOG_URL else "feed.xml"
    return {
        "blog_title":       BLOG_TITLE,
        "blog_description": BLOG_DESCRIPTION,
        "blog_author":      BLOG_AUTHOR,
        "blog_email":       BLOG_EMAIL,
        "rss_url":          rss_url,
        "copy_years":       copy_years,
    }


def wrap_in_base(content: str, title: str, root: str = "", canonical: str = "") -> str:
    base = load_template("base.html")
    canonical_tag = f'<link rel="canonical" href="{canonical}">' if canonical else ""
    return render(base,
        title        = title,
        content      = content,
        canonical_tag= canonical_tag,
        root         = root,
        sidebar      = make_sidebar_html(),
        **base_ctx())


def render_post_items(posts: list[dict]) -> str:
    item_tpl = load_template("post-item.html")
    items    = ""
    for post in posts:
        items += render(item_tpl,
            url      = f"{post['slug']}.html",
            title    = post["title"],
            date_fmt = post["date_fmt"],
            tags     = make_tags_html(post["tags"]),
            excerpt  = post.get("excerpt", ""))
    return items


def render_tag_page(tag: str, posts: list[dict]) -> str:
    """Übersichtsseite aller Beiträge mit einem bestimmten Tag."""
    tagged = [p for p in posts if tag in {t.lower() for t in p["tags"]}]
    n      = len(tagged)
    header = (f'      <a class="back-link" href="index.html">&#8592; Alle Beitr&#228;ge</a>\n'
              f'      <header class="tag-header">\n'
              f'        <p class="tag-header-label">Tag</p>\n'
              f'        <h1>{tag}</h1>\n'
              f'        <p class="tag-header-count">{n} {"Beitrag" if n == 1 else "Beitr&#228;ge"}</p>\n'
              f'      </header>\n')
    content = header + render(load_template("index.html"), items=render_post_items(tagged))
    return wrap_in_base(content, f"Tag: {tag} – {BLOG_TITLE}")


def render_index(posts: list[dict]) -> str:
    item_tpl = load_template("post-item.html")
    items    = ""
    for post in posts:
        items += render(item_tpl,
            url      = f"{post['slug']}.html",
            title    = post["title"],
            date_fmt = post["date_fmt"],
            tags     = make_tags_html(post["tags"]),
            excerpt  = post.get("excerpt", ""))
    index_tpl = load_template("index.html")
    content   = render(index_tpl, items=items)
    return wrap_in_base(content, BLOG_TITLE)


def render_post(post: dict) -> str:
    post_tpl = load_template("post.html")
    content  = render(post_tpl,
        root     = "",
        title    = post["title"],
        date_fmt = post["date_fmt"],
        tags     = make_tags_html(post["tags"]),
        author   = post.get("author", BLOG_AUTHOR),
        content  = post["html"])
    return wrap_in_base(content, f"{post['title']} – {BLOG_TITLE}")


def render_projekte() -> str:
    content = load_template("projekte.html")
    return wrap_in_base(content, f"Projekte – {BLOG_TITLE}")


def render_about() -> str:
    content = load_template("about.html")
    return wrap_in_base(content, f"About – {BLOG_TITLE}")

# ─── RSS-Feed ─────────────────────────────────────────────────────────────────

def escape_xml(text: str) -> str:
    return (str(text)
        .replace("&","&amp;").replace("<","&lt;")
        .replace(">","&gt;").replace('"',"&quot;"))


def rfc2822(dt: datetime) -> str:
    if dt == datetime.min:
        return format_datetime(localtime())
    return format_datetime(dt.replace(hour=12, minute=0, second=0))


def build_rss(posts: list[dict], output_dir: Path) -> None:
    base  = BLOG_URL or "."
    items = ""
    for post in posts:
        url    = f"{base}/{post['slug']}.html" if BLOG_URL else f"{post['slug']}.html"
        items += f"""
  <item>
    <title>{escape_xml(post['title'])}</title>
    <link>{url}</link>
    <guid isPermaLink="{'true' if BLOG_URL else 'false'}">{url}</guid>
    <pubDate>{rfc2822(post['date_dt'])}</pubDate>
    <description>{escape_xml(post.get('excerpt',''))}</description>
    <author>{escape_xml(BLOG_EMAIL)} ({escape_xml(BLOG_AUTHOR)})</author>
  </item>"""

    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{escape_xml(BLOG_TITLE)}</title>
    <link>{base}</link>
    <description>{escape_xml(BLOG_DESCRIPTION)}</description>
    <language>de</language>
    <managingEditor>{escape_xml(BLOG_EMAIL)} ({escape_xml(BLOG_AUTHOR)})</managingEditor>
    <atom:link href="{base}/feed.xml" rel="self" type="application/rss+xml"/>
    <lastBuildDate>{format_datetime(localtime())}</lastBuildDate>
{items}
  </channel>
</rss>"""
    (output_dir / "feed.xml").write_text(feed, encoding="utf-8")


# ─── Build ────────────────────────────────────────────────────────────────────

def build(output_dir: Path = OUTPUT_DIR) -> None:
    global _TAG_ICONS, _TAG_COUNTS
    print(f"🔨 Baue Blog nach '{output_dir}/' …")
    output_dir.mkdir(parents=True, exist_ok=True)

    _TAG_ICONS = _build_tag_icon_map()
    if _TAG_ICONS:
        print(f"   {len(_TAG_ICONS)} Tag-Icon(s) gefunden: {', '.join(_TAG_ICONS)}")

    posts = load_posts()
    print(f"   {len(posts)} Post(s) gefunden.")

    _TAG_COUNTS = count_tags(posts)
    if _TAG_COUNTS:
        print(f"   {len(_TAG_COUNTS)} Tag(s): " + ", ".join(f"{t} ({n})" for t, n in _TAG_COUNTS.items()))

    # Bilder kopieren
    copy_images(output_dir)
    crypto_posts.copy_static(output_dir)

    # index.html
    (output_dir / "index.html").write_text(render_index(posts), encoding="utf-8")
    print("   ✓ index.html")

    # Posts
    for post in posts:
        (output_dir / f"{post['slug']}.html").write_text(render_post(post), encoding="utf-8")
        print(f"   ✓ {post['slug']}.html")

    # Tag-Seiten
    for tag in _TAG_COUNTS:
        (output_dir / tag_url(tag)).write_text(render_tag_page(tag, posts), encoding="utf-8")
        print(f"   ✓ {tag_url(tag)}")

    # Projekte
    (output_dir / "projekte.html").write_text(render_projekte(), encoding="utf-8")
    print("   ✓ projekte.html")

    # About
    (output_dir / "about.html").write_text(render_about(), encoding="utf-8")
    print("   ✓ about.html")

    # RSS
    build_rss(posts, output_dir)
    print("   ✓ feed.xml")

    print(f"\n✅ Fertig! Öffne: {output_dir}/index.html")


# ─── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Blog Builder")
    parser.add_argument("--output", "-o", default="site",
                        help="Ausgabeverzeichnis (Standard: site)")
    args = parser.parse_args()
    build(Path(args.output))
