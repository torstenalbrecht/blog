#!/usr/bin/env python3
"""
encrypt.py – encrypts secret posts locally before they are uploaded.

Workflow:
    secret/                     ← plain-text posts (gitignored, never leave your computer)
      mein-geheimer-post.md
    python encrypt.py           ← encrypts everything new/changed to posts/
    git add posts && git push   ← only the ciphertext is uploaded

Commands:
    python encrypt.py                 # encrypt new/changed posts
    python encrypt.py --force         # encrypt all again (e.g. new passphrase)
    python encrypt.py --generate      # create a Diceware passphrase (8 words, ≈ 103 bits)
    python encrypt.py --new-titles    # give all posts new random titles
    python encrypt.py --check         # only check whether the passphrase is strong enough

Passphrase: asked for interactively or taken from the environment variable BLOG_PASSPHRASE.

Scheme (identical to static/decrypt.js):
    key = Argon2id(passphrase, salt[16], m=128 MiB, t=4, p=1, 32 bytes)
    ciphertext = AES-256-GCM(key, iv[12], JSON{title, excerpt, html, pad})
    The plain text is padded to multiples of 4 KiB so that its length reveals nothing.

Only these stay public: a random title (e.g. "KQWZE TRMBA LPXNH"), the date,
the rounded length and – only with `public_tags: true` in the front matter – the tags.
Real title, excerpt and content are encrypted. File names in posts/ are random.

Dependencies (local only, not in CI):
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
    sys.exit(f"❌ Missing dependency ({e.name}). Install with:\n"
             f"   pip install markdown argon2-cffi cryptography zxcvbn")

from build import MD_EXTENSIONS, normalize_tags, parse_date, parse_frontmatter

SECRET_DIR = Path("secret")
POSTS_DIR  = Path("posts")
MAP_FILE   = SECRET_DIR / ".map.json"          # source → target slug (stays local)
WORDLIST   = Path("tools/eff_large_wordlist.txt")
WORDLIST_URL = "https://www.eff.org/files/2016/07/18/eff_large_wordlist.txt"

ARGON_M  = 131072   # KiB = 128 MiB
ARGON_T  = 4
MIN_BITS = 80
DICE_WORDS = 8      # 8 × 12,9 Bit ≈ 103 Bit
PAD_BLOCK = 4096    # plain text is padded to multiples of 4 KiB → its length reveals hardly anything
TITLE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # without I/O, no confusion with 1/0


# ─── Passphrase ───────────────────────────────────────────────────────────────

def estimate_bits(pw: str) -> tuple[float, str]:
    try:
        from zxcvbn import zxcvbn
        return zxcvbn(pw[:72])["guesses_log10"] * math.log2(10), "zxcvbn"
    except ImportError:
        pool = (26 * bool(re.search(r"[a-z]", pw)) + 26 * bool(re.search(r"[A-Z]", pw))
                + 10 * bool(re.search(r"\d", pw)) + 33 * bool(re.search(r"[^a-zA-Z0-9]", pw)))
        return len(pw) * math.log2(pool or 1) * 0.5, "rough estimate – pip install zxcvbn"


def load_wordlist() -> list[str]:
    if not WORDLIST.exists():
        sys.exit(f"❌ Word list is missing: {WORDLIST}\n"
                 f"   mkdir -p tools && curl -o {WORDLIST} {WORDLIST_URL}")
    words = [line.split()[-1] for line in WORDLIST.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(set(words)) != 7776:
        sys.exit(f"❌ {WORDLIST}: expected 7776 unique words, found {len(set(words))}.")
    return words


def generate() -> None:
    words = load_wordlist()
    pw = "-".join(secrets.choice(words) for _ in range(DICE_WORDS))
    bits = DICE_WORDS * math.log2(len(words))
    print(f"\n   {pw}\n\n   ≈ {bits:.0f} bits of entropy. Put it in your password manager – it can't be recovered.\n")


def get_passphrase(confirm: bool) -> str:
    pw = os.environ.get("BLOG_PASSPHRASE")
    if pw is None:
        pw = getpass.getpass("Passphrase: ")
        if confirm and getpass.getpass("Repeat: ") != pw:
            sys.exit("❌ Passphrases don't match.")
    bits, how = estimate_bits(pw)
    if bits < MIN_BITS:
        sys.exit(f"❌ Passphrase too weak: ≈ {bits:.0f} bits ({how}), {MIN_BITS} are required.\n"
                 f"   Tip: python encrypt.py --generate")
    print(f"   Passphrase: ≈ {bits:.0f} bits ({how}) ✓")
    return pw


# ─── Krypto ───────────────────────────────────────────────────────────────────

def derive_key(pw: str, salt: bytes, m: int = ARGON_M, t: int = ARGON_T) -> bytes:
    return hash_secret_raw(pw.encode("utf-8"), salt, time_cost=t, memory_cost=m,
                           parallelism=1, hash_len=32, type=Type.ID)


def random_title() -> str:
    """Public random title in the style of a radio message, e.g. 'KQWZE TRMBA LPXNH'."""
    return " ".join("".join(secrets.choice(TITLE_ALPHABET) for _ in range(5)) for _ in range(3))


def pad(payload: dict) -> bytes:
    """Pad JSON to the next multiple of PAD_BLOCK (the field 'pad' is ignored when reading)."""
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
                print(f"   ⚠ {p.name}/: images ({', '.join(imgs)}) are NOT encrypted and not published.")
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
    ap = argparse.ArgumentParser(description="Encrypt secret posts locally")
    ap.add_argument("--force", action="store_true", help="encrypt all posts again")
    ap.add_argument("--generate", action="store_true", help="create a Diceware passphrase")
    ap.add_argument("--check", action="store_true", help="only check the strength of the passphrase")
    ap.add_argument("--new-titles", action="store_true", help="give all posts new random titles (implies --force)")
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
        print(f"No posts found in {SECRET_DIR}/.")
        return

    mapping = load_map()
    todo = []
    for name, src in sources:
        entry = mapping.get(name)
        dest = POSTS_DIR / f"{entry['slug']}.md" if entry else None
        if args.force or not entry or not dest.exists() or src.stat().st_mtime > entry.get("mtime", 0):
            todo.append((name, src))
    if not todo:
        print("✓ Everything up to date – nothing to encrypt.")
        return

    print(f"🔐 {len(todo)} post(s) to encrypt.")
    pw = get_passphrase(confirm=True)

    # Protection against typos: the same passphrase must open existing entries
    existing = [POSTS_DIR / f"{e['slug']}.md" for e in mapping.values()]
    existing = [p for p in existing if p.exists()]
    if existing and not args.force:
        try:
            decrypt_file(pw, existing[0])
        except InvalidTag:
            sys.exit("❌ This passphrase doesn't open the existing entries.\n"
                     "   Typo? To change the key: python encrypt.py --force")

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
        assert decrypt_file(pw, dest)["html"] == payload["html"], "round-trip check failed"
        mapping[name] = {"slug": slug, "title": title, "mtime": src.stat().st_mtime}
        print(f"   ✓ {name} → {dest}  '{title}'")

    MAP_FILE.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n✅ Done. Now: python build.py && git add posts && git commit && git push")


if __name__ == "__main__":
    main()
