#!/usr/bin/env python3
"""
encrypt.py – verschlüsselt geheime Posts lokal, bevor sie hochgeladen werden.

Workflow:
    secret/                     ← Klartext-Posts (gitignored, verlassen nie deinen Rechner)
      mein-geheimer-post.md
    python encrypt.py           ← verschlüsselt alles Neue/Geänderte nach posts/
    git add posts && git push   ← hochgeladen wird nur der Geheimtext

Befehle:
    python encrypt.py                 # neue/geänderte Posts verschlüsseln
    python encrypt.py --force         # alle neu verschlüsseln (z. B. neue Passphrase)
    python encrypt.py --generate      # Diceware-Passphrase (8 Wörter, ≈ 103 Bit) erzeugen
    python encrypt.py --new-titles    # allen Posts neue Zufallstitel geben
    python encrypt.py --check         # nur prüfen, ob die Passphrase stark genug ist

Passphrase: interaktiv abgefragt oder aus der Umgebungsvariable BLOG_PASSPHRASE.

Verfahren (identisch zu static/decrypt.js):
    Schlüssel = Argon2id(passphrase, salt[16], m=128 MiB, t=4, p=1, 32 Byte)
    Geheimtext = AES-256-GCM(Schlüssel, iv[12], JSON{title, excerpt, html, pad})
    Der Klartext wird auf Vielfache von 4 KiB aufgefüllt, damit die Länge nichts verrät.

Öffentlich bleiben nur: ein zufälliger Titel (z. B. „KQWZE TRMBA LPXNH“), das Datum,
die gerundete Länge und – nur mit `public_tags: true` im Frontmatter – die Tags.
Echter Titel, Excerpt und Inhalt sind verschlüsselt. Dateinamen in posts/ sind zufällig.

Abhängigkeiten (nur lokal, nicht in CI):
    pip install markdown argon2-cffi cryptography zxcvbn
"""

import argparse
import base64
import getpass
import json
import math
import os
import re
import secrets
import sys
import textwrap
from pathlib import Path

try:
    import markdown
    from argon2.low_level import Type, hash_secret_raw
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError as e:
    sys.exit(f"❌ Fehlende Abhängigkeit ({e.name}). Installieren mit:\n"
             f"   pip install markdown argon2-cffi cryptography zxcvbn")

from build import MD_EXTENSIONS, normalize_tags, parse_date, parse_frontmatter

SECRET_DIR = Path("secret")
POSTS_DIR  = Path("posts")
MAP_FILE   = SECRET_DIR / ".map.json"          # Quelle → Ziel-Slug (bleibt lokal)
WORDLIST   = Path("tools/eff_large_wordlist.txt")
WORDLIST_URL = "https://www.eff.org/files/2016/07/18/eff_large_wordlist.txt"

ARGON_M  = 131072   # KiB = 128 MiB
ARGON_T  = 4
MIN_BITS = 80
DICE_WORDS = 8      # 8 × 12,9 Bit ≈ 103 Bit
PAD_BLOCK = 4096    # Klartext wird auf Vielfache von 4 KiB aufgefüllt → Länge verrät kaum etwas
TITLE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # ohne I/O, keine Verwechslung mit 1/0


# ─── Passphrase ───────────────────────────────────────────────────────────────

def estimate_bits(pw: str) -> tuple[float, str]:
    try:
        from zxcvbn import zxcvbn
        return zxcvbn(pw[:72])["guesses_log10"] * math.log2(10), "zxcvbn"
    except ImportError:
        pool = (26 * bool(re.search(r"[a-z]", pw)) + 26 * bool(re.search(r"[A-Z]", pw))
                + 10 * bool(re.search(r"\d", pw)) + 33 * bool(re.search(r"[^a-zA-Z0-9]", pw)))
        return len(pw) * math.log2(pool or 1) * 0.5, "grobe Schätzung – pip install zxcvbn"


def load_wordlist() -> list[str]:
    if not WORDLIST.exists():
        sys.exit(f"❌ Wortliste fehlt: {WORDLIST}\n"
                 f"   mkdir -p tools && curl -o {WORDLIST} {WORDLIST_URL}")
    words = [line.split()[-1] for line in WORDLIST.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(set(words)) != 7776:
        sys.exit(f"❌ {WORDLIST}: erwartet 7776 eindeutige Wörter, gefunden {len(set(words))}.")
    return words


def generate() -> None:
    words = load_wordlist()
    pw = "-".join(secrets.choice(words) for _ in range(DICE_WORDS))
    bits = DICE_WORDS * math.log2(len(words))
    print(f"\n   {pw}\n\n   ≈ {bits:.0f} Bit Entropie. In den Passwortmanager – sie ist nicht wiederherstellbar.\n")


def get_passphrase(confirm: bool) -> str:
    pw = os.environ.get("BLOG_PASSPHRASE")
    if pw is None:
        pw = getpass.getpass("Passphrase: ")
        if confirm and getpass.getpass("Wiederholen: ") != pw:
            sys.exit("❌ Passphrasen stimmen nicht überein.")
    bits, how = estimate_bits(pw)
    if bits < MIN_BITS:
        sys.exit(f"❌ Passphrase zu schwach: ≈ {bits:.0f} Bit ({how}), nötig sind {MIN_BITS}.\n"
                 f"   Tipp: python encrypt.py --generate")
    print(f"   Passphrase: ≈ {bits:.0f} Bit ({how}) ✓")
    return pw


# ─── Krypto ───────────────────────────────────────────────────────────────────

def derive_key(pw: str, salt: bytes, m: int = ARGON_M, t: int = ARGON_T) -> bytes:
    return hash_secret_raw(pw.encode("utf-8"), salt, time_cost=t, memory_cost=m,
                           parallelism=1, hash_len=32, type=Type.ID)


def random_title() -> str:
    """Öffentlicher Zufallstitel im Funkspruch-Stil, z. B. 'KQWZE TRMBA LPXNH'."""
    return " ".join("".join(secrets.choice(TITLE_ALPHABET) for _ in range(5)) for _ in range(3))


def pad(payload: dict) -> bytes:
    """JSON auf das nächste Vielfache von PAD_BLOCK auffüllen (Feld 'pad' wird beim Lesen ignoriert)."""
    raw = json.dumps({**payload, "pad": ""}, ensure_ascii=False).encode("utf-8")
    target = -(-len(raw) // PAD_BLOCK) * PAD_BLOCK
    return json.dumps({**payload, "pad": " " * (target - len(raw))}, ensure_ascii=False).encode("utf-8")


def encrypt_payload(pw: str, payload: dict) -> dict:
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    ct = AESGCM(derive_key(pw, salt)).encrypt(iv, pad(payload), None)
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {"salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def decrypt_file(pw: str, path: Path) -> dict:
    meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    salt = base64.b64decode(meta["salt"])
    key = derive_key(pw, salt, int(meta.get("kdf_m", ARGON_M)), int(meta.get("kdf_t", ARGON_T)))
    pt = AESGCM(key).decrypt(base64.b64decode(meta["iv"]), base64.b64decode(re.sub(r"\s+", "", body)), None)
    return json.loads(pt)


# ─── Posts ────────────────────────────────────────────────────────────────────

def find_sources() -> list[tuple[str, Path]]:
    out = []
    for p in sorted(SECRET_DIR.iterdir()) if SECRET_DIR.exists() else []:
        if p.is_file() and p.suffix == ".md":
            out.append((p.name, p))
        elif p.is_dir() and (p / "index.md").exists():
            imgs = [f.name for f in p.iterdir() if f.is_file() and f.name != "index.md"]
            if imgs:
                print(f"   ⚠ {p.name}/: Bilder ({', '.join(imgs)}) werden NICHT verschlüsselt und nicht veröffentlicht.")
            out.append((p.name, p / "index.md"))
    return out


def load_map() -> dict:
    try:
        return json.loads(MAP_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_post(dest: Path, meta: dict, enc: dict, title: str) -> None:
    date = str(meta.get("date", "")).strip()
    fm = [f"title: {title}"] + ([f"date: {date}"] if date else [])
    if str(meta.get("public_tags", "")).lower() in ("true", "yes", "ja", "1"):
        tags = normalize_tags(meta.get("tags", []))
        if tags:
            fm.append(f"tags: [{', '.join(tags)}]")
    fm += ["encrypted: argon2id", f"kdf_m: {ARGON_M}", f"kdf_t: {ARGON_T}",
           f"salt: {enc['salt']}", f"iv: {enc['iv']}"]
    body = "\n".join(textwrap.wrap(enc["ct"], 76))
    dest.write_text("---\n" + "\n".join(fm) + "\n---\n" + body + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Geheime Posts lokal verschlüsseln")
    ap.add_argument("--force", action="store_true", help="alle Posts neu verschlüsseln")
    ap.add_argument("--generate", action="store_true", help="Diceware-Passphrase erzeugen")
    ap.add_argument("--check", action="store_true", help="nur Passphrase-Stärke prüfen")
    ap.add_argument("--new-titles", action="store_true", help="allen Posts neue Zufallstitel geben (impliziert --force)")
    args = ap.parse_args()
    if args.new_titles:
        args.force = True

    if args.generate:
        return generate()
    if args.check:
        get_passphrase(confirm=False)
        return

    sources = find_sources()
    if not sources:
        print(f"Keine Posts in {SECRET_DIR}/ gefunden.")
        return

    mapping = load_map()
    todo = []
    for name, src in sources:
        entry = mapping.get(name)
        dest = POSTS_DIR / f"{entry['slug']}.md" if entry else None
        if args.force or not entry or not dest.exists() or src.stat().st_mtime > entry.get("mtime", 0):
            todo.append((name, src))
    if not todo:
        print("✓ Alles aktuell – nichts zu verschlüsseln.")
        return

    print(f"🔐 {len(todo)} Post(s) zu verschlüsseln.")
    pw = get_passphrase(confirm=True)

    # Schutz vor Tippfehlern: dieselbe Passphrase muss bestehende Einträge öffnen
    existing = [POSTS_DIR / f"{e['slug']}.md" for e in mapping.values()]
    existing = [p for p in existing if p.exists()]
    if existing and not args.force:
        try:
            decrypt_file(pw, existing[0])
        except InvalidTag:
            sys.exit("❌ Diese Passphrase öffnet die bestehenden Einträge nicht.\n"
                     "   Tippfehler? Für einen Schlüsselwechsel: python encrypt.py --force")

    POSTS_DIR.mkdir(exist_ok=True)
    md = markdown.Markdown(extensions=MD_EXTENSIONS)
    for name, src in todo:
        meta, body = parse_frontmatter(src.read_text(encoding="utf-8"))
        md.reset()
        payload = {"title": meta.get("title", src.stem), "excerpt": meta.get("excerpt", ""), "html": md.convert(body)}
        entry = mapping.get(name)
        title = entry.get("title") if entry and not args.new_titles else None
        title = title or random_title()
        if entry:
            slug = entry["slug"]
        else:
            d = parse_date(meta.get("date", ""))
            slug = f"{d:%Y-%m-%d}-x{secrets.token_hex(4)}" if d.year > 1 else f"x{secrets.token_hex(6)}"
        dest = POSTS_DIR / f"{slug}.md"
        write_post(dest, meta, encrypt_payload(pw, payload), title)
        assert decrypt_file(pw, dest)["html"] == payload["html"], "Rundlauf-Prüfung fehlgeschlagen"
        mapping[name] = {"slug": slug, "title": title, "mtime": src.stat().st_mtime}
        print(f"   ✓ {name} → {dest}  „{title}“")

    MAP_FILE.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n✅ Fertig. Jetzt: python build.py && git add posts && git commit && git push")


if __name__ == "__main__":
    main()
