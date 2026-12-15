**English** · [Deutsch](README.de.md)

# Blog

A static blog generator written in Python. Markdown in, HTML out — no frameworks, no database, no dependencies beyond the standard library and `markdown`.

---

## Project Structure

```
blog/
├── build.py              ← Build script
├── deploy.sh             ← Deploy script (LXD, GitLab Pages, Cloudflare Pages)
├── deploy.env.example    ← Configuration template (copy to deploy.env)
├── .gitignore
├── .gitlab-ci.yml        ← Automatic GitLab Pages deployment via CI
│
├── posts/                ← Your blog posts as Markdown files
│   ├── my-post.md        ← Simple post
│   └── with-images/      ← Post with its own images
│       ├── index.md
│       └── photo.jpg
│
├── images/               ← Shared images available to all posts
├── tags/                 ← Tag icons (filename = tag name, e.g. python.svg)
├── templates/            ← HTML templates
│   ├── base.html         ← Layout, CSS, header, footer
│   ├── index.html        ← Post list page
│   ├── post-item.html    ← Single item in the post list
│   ├── post.html         ← Single post page
│   ├── projekte.html     ← Projects page
│   └── about.html        ← About page
│
└── dist/                 ← Generated website (created by build.py, not checked in)
```

---

## Requirements

```bash
pip install markdown
```

---

## Writing Posts

Create a `.md` file in `posts/` with a YAML frontmatter header:

```markdown
---
title: My Post Title
date: 2026-03-13
author: Your Name
tags: [python, web]
excerpt: A short description shown on the index page.
---

Your content here.
```

### Posts with Images

For posts that need their own images, use a folder instead of a single file:

```
posts/
└── my-post/
    ├── index.md
    ├── photo.jpg
    └── diagram.png
```

Reference images in Markdown like this:

```markdown
![Alt text](my-post/photo.jpg)
```

Shared images (available to all posts) go in `images/`:

```markdown
![Alt text](images/logo.png)
```

---

## Tag Icons

Drop an image into `tags/` — the filename must match the tag name:

```
tags/
├── python.svg     → matches tag "python"
├── web.png        → matches tag "web"
└── linux.svg      → matches tag "linux"
```

SVG is recommended. For raster formats (PNG, JPG) use **32×32 px** minimum, **64×64 px** for retina screens.

On macOS, resize with the built-in `sips` tool:

```bash
sips -z 32 32 icon.png --out icon-32.png
```

---

## Building

```bash
python3 build.py                  # Build to dist/
python3 build.py --output public  # Build to a custom directory
```

---

## Deploying

Copy the configuration template and fill in your details:

```bash
cp deploy.env.example deploy.env
```

Then deploy to your target:

```bash
./deploy.sh lxd          # rsync or scp to an SSH server
./deploy.sh gitlab       # Push built HTML to gl-pages branch
./deploy.sh cloudflare   # Wrangler push to Cloudflare Pages
./deploy.sh all          # All three targets
```

### LXD / SSH Server

Set `LXD_METHOD` in `deploy.env`:

```bash
LXD_METHOD=rsync   # Fast, only transfers changed files (default)
LXD_METHOD=scp     # Simple, no rsync required on the server
```

### GitLab Pages (manual deploy)

The `gitlab` target pushes the built site directly to a `gl-pages` branch — no CI pipeline needed:

```bash
./deploy.sh gitlab
```

On GitLab go to `Settings → Pages` and point it to the `gl-pages` branch.

### GitLab Pages (automatic via CI)

The included `.gitlab-ci.yml` builds and deploys automatically on every push to `main`. No extra setup needed beyond enabling Pages in your GitLab project settings.

### Cloudflare Pages

Requires `wrangler`:

```bash
npm install -g wrangler
wrangler login
./deploy.sh cloudflare
```

---

## Customisation

All visual changes are made in `templates/` — no Python required:

| File | What to edit |
|---|---|
| `base.html` | CSS, fonts, header, footer, navigation |
| `about.html` | About page content |
| `projekte.html` | Projects page content |
| `post.html` | Single post layout |
| `index.html` | Post list layout |

To add a new static page:
1. Create `templates/mypage.html`
2. Add a `render_mypage()` function in `build.py` (copy from `render_about`)
3. Add the output line in the `build()` function
4. Add a link in `templates/base.html`

---

## Configuration

All blog settings are at the top of `build.py`:

```python
BLOG_TITLE       = "Mein Blog"
BLOG_DESCRIPTION = "Gedanken, Projekte und mehr."
BLOG_AUTHOR      = ""
BLOG_EMAIL       = ""
BLOG_URL         = ""   # e.g. "https://torstenalbrecht.com" — leave empty for local use
```

---

## Privacy

The generated site has no tracking, no cookies, and no external requests — except for Google Fonts if you change the font stack in `base.html` to a web font. The default font is **Menlo** (macOS system font), which requires no external loading.

---

## License

Personal use. Do whatever you want with it.