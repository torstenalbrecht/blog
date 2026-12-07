"""
Verschlüsselte Posts für build.py.

Ein verschlüsselter Post liegt in posts/ als Markdown-Datei mit Frontmatter
`encrypted: argon2id` und Base64-Geheimtext als Body (erzeugt von encrypt.py).
Der Klartext liegt nur lokal in secret/ und wird nie eingecheckt.

Der Build braucht keine Passphrase und keine Krypto-Bibliotheken: er rendert
nur den Geheimtext plus ein kleines Entschlüsselungs-Formular. Entschlüsselt
wird ausschließlich im Browser der Leserin / des Lesers.
"""

import html
import re
import shutil
from datetime import datetime
from pathlib import Path

STATIC_DIR = Path("static")

# hash-wasm 4.12.0 (MIT) – Argon2id als WebAssembly, mit Subresource Integrity
ARGON2_JS = "https://cdn.jsdelivr.net/npm/hash-wasm@4.12.0/dist/argon2.umd.min.js"
ARGON2_SRI = "sha384-tP0Wy54CKmng7i9EoTlPySD0hBx6Octj0VS6MfwlnUu111MPa+JLm0CCbep6XJ1W"

ENCRYPTED_TITLE = "Verschlüsselter Eintrag"

_B64 = re.compile(r"^[A-Za-z0-9+/]+=*$")
_TITLE = re.compile(r"^[A-Z0-9 \-]{1,40}$")   # Zufallstitel aus encrypt.py, sonst Standardtitel

CIPHER_CSS = """<style>
  .cipher-box { border: 1px solid var(--border); background: var(--surface); padding: 1.5rem; border-radius: 4px; }
  .cipher-groups { font-family: var(--font-mono); font-size: 0.85rem; line-height: 1.9; color: var(--accent2);
                   white-space: pre-wrap; overflow-wrap: anywhere; word-spacing: 0.4em; margin: 0 0 1.5rem; }
  .cipher-unlock { display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: center; }
  .cipher-unlock label { width: 100%; color: var(--muted); font-size: 0.85rem; letter-spacing: 0.05em; }
  .cipher-unlock input { flex: 1 1 16rem; min-height: 44px; padding: 0.4rem 0.7rem; font: 16px var(--font-mono);
                         border: 1px solid var(--border); border-radius: 3px; background: var(--bg); color: var(--text); }
  .cipher-unlock button, .cipher-lock { min-height: 44px; padding: 0 1.1rem; font: inherit; font-size: 0.95rem; cursor: pointer;
                         border: 1px solid var(--accent); background: var(--accent); color: var(--bg); border-radius: 3px; }
  .cipher-lock { background: transparent; color: var(--accent); margin-top: 2rem; }
  .cipher-status { width: 100%; color: var(--muted); font-size: 0.9rem; font-style: italic; min-height: 1.5em; }
  .cipher-note { color: var(--muted); font-size: 0.85rem; margin-top: 1rem; }
</style>"""


def is_plain_secret(meta: dict) -> bool:
    """True, wenn ein Post als geheim markiert, aber noch nicht verschlüsselt ist."""
    return str(meta.get("encrypt", "")).strip().lower() in ("true", "yes", "ja", "1")


def _clean_b64(value, field: str, source: str) -> str:
    v = re.sub(r"\s+", "", str(value or ""))
    if not v or not _B64.match(v):
        raise SystemExit(f"❌ {source}: Feld '{field}' fehlt oder ist kein Base64.")
    return v


def _groups(b64: str, limit: int | None = None) -> str:
    s = b64.rstrip("=")
    if limit:
        s = s[:limit]
    return " ".join(s[i:i + 5] for i in range(0, len(s), 5))


def load_encrypted(slug: str, meta: dict, body: str, parse_date, format_date, normalize_tags) -> dict:
    src = f"posts/{slug}"
    if str(meta.get("encrypted")).strip().lower() != "argon2id":
        raise SystemExit(f"❌ {src}: unbekanntes Verfahren encrypted: {meta.get('encrypted')!r}")
    ct   = _clean_b64(body, "Geheimtext", src)
    salt = _clean_b64(meta.get("salt"), "salt", src)
    iv   = _clean_b64(meta.get("iv"), "iv", src)
    m    = int(meta.get("kdf_m", 65536))   # alte Posts: 64 MiB / t=3 – bleiben lesbar
    t    = int(meta.get("kdf_t", 3))
    date_dt = parse_date(meta.get("date", ""))
    title   = str(meta.get("title", "")).strip()
    title   = title if _TITLE.match(title) else ENCRYPTED_TITLE

    box = (
        f"{CIPHER_CSS}\n"
        f'<div class="cipher-box" data-m="{m}" data-t="{t}" data-salt="{salt}" data-iv="{iv}" data-ct="{ct}">\n'
        f'  <pre class="cipher-groups">{html.escape(_groups(ct))}</pre>\n'
        f'  <form class="cipher-unlock" autocomplete="off">\n'
        f'    <label for="cipher-pw">Dieser Eintrag ist mit AES-256-GCM verschlüsselt. Passphrase:</label>\n'
        f'    <input id="cipher-pw" type="password" spellcheck="false" autocapitalize="off">\n'
        f'    <button type="submit">Entschlüsseln</button>\n'
        f'    <p class="cipher-status" aria-live="polite"></p>\n'
        f'  </form>\n'
        f'  <p class="cipher-note">Entschlüsselt wird nur in deinem Browser. Die Passphrase wird nirgends hin gesendet.</p>\n'
        f'</div>\n'
        f'<div class="cipher-plain" hidden></div>\n'
        f'<script src="{ARGON2_JS}" integrity="{ARGON2_SRI}" crossorigin="anonymous"></script>\n'
        f'<script src="static/decrypt.js"></script>\n'
    )
    return {
        "slug":      slug,
        "title":     title,
        "date_fmt":  format_date(date_dt) if date_dt != datetime.min else "",
        "date_dt":   date_dt,
        "author":    meta.get("author", "Toddi"),
        "tags":      normalize_tags(meta.get("tags", [])),
        "excerpt":   _groups(ct, 60) + " …",
        "html":      box,
        "post_dir":  None,
        "encrypted": True,
    }


def copy_static(output_dir: Path) -> None:
    """static/ → <output>/static/ (decrypt.js)."""
    if not STATIC_DIR.exists():
        return
    dest = output_dir / "static"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(STATIC_DIR, dest)
    print(f"   ✓ static/ ({len([f for f in dest.iterdir() if f.is_file()])} Datei(en))")
