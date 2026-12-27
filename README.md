**English** · [Deutsch](README.de.md)

# Blog

A static blog generator written in Python. Markdown in, HTML out: no framework and no database. Posts can be encrypted
on your own machine before they are uploaded; readers decrypt them in the browser with a passphrase.

## Project structure

```
blog/
├── build.py              ← builds the website
├── crypto_posts.py       ← shows encrypted posts (used by build.py)
├── encrypt.py            ← encrypts secret posts, local only
├── vault.sh              ← keeps secret/ in an encrypted disk image (macOS)
├── .gitlab-ci.yml        ← GitLab Pages via CI
├── posts/                ← posts as Markdown, encrypted ones as ciphertext
├── static/decrypt.js     ← decryption in the browser
├── tags/                 ← tag icons (filename = tag name)
├── templates/            ← HTML templates and CSS
└── dist/                 ← output of earlier builds, no longer written by build.py
```

Local only and in `.gitignore`: `site/` and `public/` (build output), `secret/` (plain text of secret posts).

## Building

```bash
pip install markdown
python3 build.py                  # builds to site/
python3 build.py --output public  # builds to another directory
```

The build creates the post list, one page per post, one page per tag, the projects and about pages and the RSS feed (`feed.xml`).

## Writing posts

Create a `.md` file in `posts/`:

```markdown
---
title: My post title
date: 2026-03-13
author: Your name
tags: [python, web]
excerpt: A short description shown on the index page.
---

Your content here.
```

If a post needs its own images, use a folder:

```
posts/my-post/
├── index.md
└── photo.jpg      → ![Alt text](my-post/photo.jpg)
```

Images shared by several posts go in `images/` (create the folder if needed) and are linked as `images/logo.png`.

### Tag icons

An image in `tags/` whose filename matches the tag appears next to it, e.g. `tags/python.svg` for the tag "python".
SVG is best; raster images should be at least 64×64 px.

## Encrypted posts

Plain text stays in `secret/` on your machine. Only ciphertext gets into `posts/` and therefore into Git.

```bash
pip install markdown argon2-cffi cryptography zxcvbn

python3 encrypt.py                # encrypts new and changed posts from secret/
python3 build.py
git add posts && git commit && git push
```

Posts in `secret/` have the same format as normal ones. More commands:

| Command | Purpose |
|---|---|
| `encrypt.py --generate` | creates a passphrase of eight words (about 103 bits) |
| `encrypt.py --check` | only checks whether a passphrase is strong enough |
| `encrypt.py --force` | re-encrypts everything, e.g. with a new passphrase |
| `encrypt.py --new-titles` | gives all posts new random titles |

`--generate` needs the EFF word list once:

```bash
mkdir -p tools && curl -o tools/eff_large_wordlist.txt https://www.eff.org/files/2016/07/18/eff_large_wordlist.txt
```

**Good to know**

- **Method:** Argon2id (128 MiB, 4 passes) derives the key from the passphrase, AES-256-GCM encrypts title, excerpt and content.
- **Still public:** a random title, the date, the length rounded to 4 KiB and, only with `public_tags: true`, the tags.
- **Images** in secret posts are neither encrypted nor published. The script warns about them.
- **A lost passphrase cannot be recovered.** A new one does not protect old versions: they stay in the Git history and open with the old passphrase.
- **Safety net:** `build.py` stops if a post marked `encrypt: true` is in `posts/` as plain text.

### Protecting secret/ (macOS)

`vault.sh` turns `secret/` into an encrypted APFS image. The password comes from 1Password (command line tool `op`).

```bash
./vault.sh create    # once: creates the image and moves existing posts into it
./vault.sh open      # mounts it at secret/
./vault.sh close     # unmounts it
./vault.sh status
```

`BLOG_VAULT_IMAGE` and `BLOG_VAULT_OP_REF` change the location of the image and the 1Password entry.

## Publishing

On every push to `main`, `.gitlab-ci.yml` builds the site and publishes it on GitLab Pages. The passphrase is not needed for this.

For your own web server, run `python3 build.py` and serve the `site/` folder.

## Customising

Title, author, email and address are at the top of `build.py`. `BLOG_URL` is used for the links in the RSS feed, so it has to be
the address the blog is actually served from.

| Template | Content |
|---|---|
| `base.html` | layout, CSS, header, footer, navigation |
| `index.html`, `post-item.html` | post list and a single entry in it |
| `post.html` | single post |
| `about.html`, `projekte.html` | about and projects pages |

To add a static page: create the template, copy `render_about()` in `build.py`, call it in `build()` and link it in `base.html`.

## Privacy

No tracking, no cookies, no web fonts. Normal pages load nothing from other servers. Encrypted posts load the Argon2 library
[hash-wasm](https://github.com/Daninet/hash-wasm) from cdn.jsdelivr.net, pinned with Subresource Integrity. The passphrase never leaves the browser.

## Licence

Personal use. Do whatever you want with it.
