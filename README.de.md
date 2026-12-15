[English](README.md) · **Deutsch**

# Blog

Ein statischer Blog-Generator in Python. Markdown rein, HTML raus: keine Frameworks, keine Datenbank, keine Abhängigkeiten außer der Standardbibliothek und `markdown`.

---

## Projektstruktur

```
blog/
├── build.py              ← Build-Skript
├── deploy.sh             ← Deploy-Skript (LXD, GitLab Pages, Cloudflare Pages)
├── deploy.env.example    ← Konfigurationsvorlage (nach deploy.env kopieren)
├── .gitignore
├── .gitlab-ci.yml        ← Automatisches Deployment auf GitLab Pages per CI
│
├── posts/                ← Deine Blogbeiträge als Markdown-Dateien
│   ├── my-post.md        ← Einfacher Beitrag
│   └── with-images/      ← Beitrag mit eigenen Bildern
│       ├── index.md
│       └── photo.jpg
│
├── images/               ← Gemeinsame Bilder für alle Beiträge
├── tags/                 ← Tag-Icons (Dateiname = Tag-Name, z. B. python.svg)
├── templates/            ← HTML-Vorlagen
│   ├── base.html         ← Layout, CSS, Kopf- und Fußzeile
│   ├── index.html        ← Übersicht der Beiträge
│   ├── post-item.html    ← Ein Eintrag in der Übersicht
│   ├── post.html         ← Seite eines einzelnen Beitrags
│   ├── projekte.html     ← Projektseite
│   └── about.html        ← Über-mich-Seite
│
└── dist/                 ← Erzeugte Website (von build.py angelegt, nicht eingecheckt)
```

---

## Voraussetzungen

```bash
pip install markdown
```

---

## Beiträge schreiben

Lege in `posts/` eine `.md`-Datei mit YAML-Frontmatter an:

```markdown
---
title: Titel des Beitrags
date: 2026-03-13
author: Dein Name
tags: [python, web]
excerpt: Eine kurze Beschreibung für die Übersichtsseite.
---

Dein Inhalt.
```

### Beiträge mit Bildern

Braucht ein Beitrag eigene Bilder, nimm statt einer einzelnen Datei einen Ordner:

```
posts/
└── my-post/
    ├── index.md
    ├── photo.jpg
    └── diagram.png
```

Bilder bindest du in Markdown so ein:

```markdown
![Alternativtext](my-post/photo.jpg)
```

Gemeinsame Bilder (für alle Beiträge verfügbar) kommen nach `images/`:

```markdown
![Alternativtext](images/logo.png)
```

---

## Tag-Icons

Lege ein Bild in `tags/` ab. Der Dateiname muss dem Tag-Namen entsprechen:

```
tags/
├── python.svg     → passt zum Tag „python“
├── web.png        → passt zum Tag „web“
└── linux.svg      → passt zum Tag „linux“
```

Empfohlen ist SVG. Für Rasterformate (PNG, JPG) mindestens **32×32 px**, für Retina-Bildschirme **64×64 px**.

Unter macOS lässt sich die Größe mit dem eingebauten `sips` ändern:

```bash
sips -z 32 32 icon.png --out icon-32.png
```

---

## Bauen

```bash
python3 build.py                  # nach dist/ bauen
python3 build.py --output public  # in ein anderes Verzeichnis bauen
```

---

## Veröffentlichen

Kopiere die Konfigurationsvorlage und trage deine Daten ein:

```bash
cp deploy.env.example deploy.env
```

Dann auf das gewünschte Ziel veröffentlichen:

```bash
./deploy.sh lxd          # rsync oder scp auf einen SSH-Server
./deploy.sh gitlab       # fertiges HTML in den Branch gl-pages pushen
./deploy.sh cloudflare   # per Wrangler auf Cloudflare Pages
./deploy.sh all          # alle drei Ziele
```

### LXD / SSH-Server

`LXD_METHOD` in `deploy.env` setzen:

```bash
LXD_METHOD=rsync   # schnell, überträgt nur geänderte Dateien (Standard)
LXD_METHOD=scp     # einfach, rsync auf dem Server nicht nötig
```

### GitLab Pages (manuell)

Das Ziel `gitlab` pusht die fertige Seite direkt in einen Branch `gl-pages`, ohne CI-Pipeline:

```bash
./deploy.sh gitlab
```

In GitLab unter `Settings → Pages` den Branch `gl-pages` auswählen.

### GitLab Pages (automatisch per CI)

Die mitgelieferte `.gitlab-ci.yml` baut und veröffentlicht bei jedem Push auf `main` automatisch. Dafür musst du nur Pages in den Projekteinstellungen aktivieren.

### Cloudflare Pages

Braucht `wrangler`:

```bash
npm install -g wrangler
wrangler login
./deploy.sh cloudflare
```

---

## Anpassen

Alle optischen Änderungen passieren in `templates/`, ganz ohne Python:

| Datei | Was du dort änderst |
|---|---|
| `base.html` | CSS, Schriften, Kopf- und Fußzeile, Navigation |
| `about.html` | Inhalt der Über-mich-Seite |
| `projekte.html` | Inhalt der Projektseite |
| `post.html` | Layout eines einzelnen Beitrags |
| `index.html` | Layout der Übersicht |

Eine neue statische Seite anlegen:
1. `templates/mypage.html` erstellen
2. In `build.py` eine Funktion `render_mypage()` ergänzen (von `render_about` kopieren)
3. Die Ausgabezeile in der Funktion `build()` hinzufügen
4. Einen Link in `templates/base.html` setzen

---

## Konfiguration

Alle Blog-Einstellungen stehen oben in `build.py`:

```python
BLOG_TITLE       = "Mein Blog"
BLOG_DESCRIPTION = "Gedanken, Projekte und mehr."
BLOG_AUTHOR      = ""
BLOG_EMAIL       = ""
BLOG_URL         = ""   # z. B. "https://torstenalbrecht.com" – für lokale Nutzung leer lassen
```

---

## Datenschutz

Die erzeugte Seite hat kein Tracking, keine Cookies und keine externen Anfragen. Ausnahme: Google Fonts, wenn du in `base.html` auf eine Webschrift umstellst. Standardschrift ist **Menlo** (macOS-Systemschrift), die nichts von außen nachlädt.

---

## Lizenz

Für den privaten Gebrauch. Mach damit, was du willst.
