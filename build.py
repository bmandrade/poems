#!/usr/bin/env python3
"""Build the poetry site.

    pip install -r requirements.txt
    python build.py            # writes the site to _site/
    python build.py --serve    # builds, then serves on http://localhost:8000

What you edit:
    content/site.yml          title, intro, links
    content/poems/*.md        your poems, one file each
    content/anthology/*.md    poems by others, in full (public domain only)
    content/elsewhere.yml     poems by others that live elsewhere (links + your note)
    content/pages/about.md    a few lines about the site

Poems are written as plain text: one line per line, a blank line between stanzas.
Leading spaces indent a line. A line containing only  * * *  makes a section break.
Write [[TODO: something]] anywhere to leave a visible placeholder; the build lists them.
"""
import datetime as dt
import html
import re
import shutil
import sys
from email.utils import format_datetime
from pathlib import Path

import markdown
import yaml
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup

ROOT = Path(__file__).parent
CONTENT = ROOT / "content"
OUT = ROOT / "_site"
TODO_RE = re.compile(r"\[\[\s*TODO:?\s*(.*?)\]\]", re.S)
TODOS: list[tuple[str, str]] = []
_source = ["?"]


def _todos(text):
    def span(m):
        TODOS.append((_source[0], m.group(1).strip()))
        return f'<span class="todo">{m.group(1).strip() or "…"}</span>'
    return TODO_RE.sub(span, text)


def render_md(text, inline=False):
    if not text:
        return Markup("")
    out = markdown.markdown(str(text), extensions=["smarty"])
    if inline and out.startswith("<p>") and out.endswith("</p>") and out.count("<p>") == 1:
        out = out[3:-4]
    return Markup(_todos(out))


def render_poem(text):
    """Plain text -> stanzas and lines. Keeps line breaks and indentation exactly."""
    stanzas = re.split(r"\n[ \t]*\n", text.strip("\n"))
    parts = []
    for st in stanzas:
        if st.strip() in ("* * *", "***", "~"):
            parts.append('<hr class="break">')
            continue
        lines = []
        for raw in st.split("\n"):
            raw = raw.rstrip()
            indent = len(raw) - len(raw.lstrip(" "))
            body = render_md(raw.strip(), inline=True) if raw.strip() else ""
            style = f' style="--i:{indent}"' if indent else ""
            lines.append(f'<span class="line"{style}>{body}</span>')
        parts.append('<p class="stanza">' + "\n".join(lines) + "</p>")
    return Markup("\n".join(parts))


def plain(text):
    text = TODO_RE.sub("", str(text or ""))
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>]", "", text)).strip()


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        return yaml.safe_load(fm) or {}, body.strip("\n")
    return {}, text


def as_date(d):
    if d is None or isinstance(d, dt.date):
        return d
    s = str(d)
    return dt.date(int(s), 1, 1) if re.fullmatch(r"\d{4}", s) else dt.date.fromisoformat(s)


def load_dir(name, kind):
    items = []
    for p in sorted((CONTENT / name).glob("*.md")):
        if p.name.startswith("_"):
            continue
        meta, body = front_matter(p)
        if meta.get("hidden"):
            continue
        meta.setdefault("title", p.stem.replace("-", " ").capitalize())
        meta["date"] = as_date(meta.get("date"))
        meta.update(slug=p.stem, body=body, kind=kind, url=f"{name}/{p.stem}.html",
                    source=f"content/{name}/{p.name}",
                    first_line=plain(next((l for l in body.splitlines() if l.strip()), "")))
        items.append(meta)
    return items


def build():
    TODOS.clear()
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT)

    site = yaml.safe_load((CONTENT / "site.yml").read_text(encoding="utf-8"))
    site["base_url"] = (site.get("base_url") or "").rstrip("/")
    site["built"] = dt.date.today()

    poems = load_dir("poems", "poem")
    order = site.get("order", "newest")
    if order == "newest":
        poems.sort(key=lambda p: p["date"] or dt.date.min, reverse=True)
    elif order == "oldest":
        poems.sort(key=lambda p: p["date"] or dt.date.max)
    else:  # "manual": by `position` in front matter, then title
        poems.sort(key=lambda p: (p.get("position", 999), p["title"]))
    anthology = load_dir("anthology", "anthology")
    anthology.sort(key=lambda p: (str(p.get("author", "")).split()[-1:], p["title"]))
    ext = yaml.safe_load((CONTENT / "elsewhere.yml").read_text(encoding="utf-8")) or {}
    about_meta, about = front_matter(CONTENT / "pages" / "about.md")

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["md"] = lambda t: render_md(t, inline=True)
    env.filters["mdblock"] = render_md
    env.filters["plain"] = plain
    env.filters["year"] = lambda d: str(d.year) if d else ""
    common = dict(site=site, poems=poems, anthology=anthology, elsewhere=ext.get("items") or [])
    pages = []

    def write(path, template, source, title=None, description=None, og_type="website", **ctx):
        _source[0] = source
        canonical = site["base_url"] + "/" + ("" if path == "index.html" else path)
        meta = dict(title=title, description=description or site["description"],
                    canonical=canonical, og_type=og_type)
        out = env.get_template(template).render(root="../" * path.count("/"), meta=meta, **common, **ctx)
        (OUT / path).parent.mkdir(parents=True, exist_ok=True)
        (OUT / path).write_text(out, encoding="utf-8")
        pages.append(canonical)

    write("index.html", "index.html", "content/site.yml + content/elsewhere.yml")
    write("about.html", "page.html", "content/pages/about.md", title=about_meta.get("title", "About"),
          body=about)
    for group in (poems, anthology):
        for i, p in enumerate(group):
            _source[0] = p["source"]
            poem_html = render_poem(p["body"])
            write(p["url"], "poem.html", p["source"], title=p["title"],
                  description=(f'{p["title"]}' + (f' by {p["author"]}' if p.get("author") else f' by {site["author"]}')
                               + (f': “{p["first_line"]}”' if p["first_line"] else "")),
                  og_type="article", poem=p, poem_html=poem_html,
                  prev=group[i - 1] if i > 0 else None, next=group[i + 1] if i + 1 < len(group) else None)

    # RSS (your poems only), sitemap, robots
    def rfc822(d):
        return format_datetime(dt.datetime.combine(d or site["built"], dt.time(12), dt.timezone.utc))
    items = "".join(
        f"<item><title>{html.escape(p['title'])}</title><link>{site['base_url']}/{p['url']}</link>"
        f"<guid>{site['base_url']}/{p['url']}</guid><pubDate>{rfc822(p['date'])}</pubDate>"
        f"<description>{html.escape(p['first_line'])}</description></item>" for p in poems[:30])
    (OUT / "feed.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">'
        f"<channel><title>{html.escape(site['title'])}</title><link>{site['base_url']}/</link>"
        f'<atom:link href="{site["base_url"]}/feed.xml" rel="self" type="application/rss+xml"/>'
        f"<description>{html.escape(site['description'])}</description><language>en</language>"
        f"{items}</channel></rss>\n", encoding="utf-8")
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in pages) + "</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {site['base_url']}/sitemap.xml\n",
                                    encoding="utf-8")

    print(f"Built {OUT}/  ({len(poems)} poems, {len(anthology)} in the anthology, {len(pages)} pages)")
    todos = list(dict.fromkeys(TODOS))
    if todos:
        print(f"\n{len(todos)} placeholders still to fill in:")
        for src, t in todos:
            print(f"  {src}: {t}")


def serve():
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    print("Serving on http://localhost:8000  (Ctrl-C to stop)")
    try:
        http.server.ThreadingHTTPServer(("", 8000), handler).serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    build()
    if "--serve" in sys.argv:
        serve()
