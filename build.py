#!/usr/bin/env python3
"""Build the poetry site.

    pip install -r requirements.txt
    python build.py            # writes the site to _site/
    python build.py --serve    # builds, then serves on http://localhost:8000

What you edit:
    content/site.yml          name, tagline, headings, short editorial lines
    content/poems/*.md        your poems, one file each
    content/anthology/*.md    poems by others, in full (public domain only)
    content/elsewhere.yml     poems by others still in copyright: links + a note
    content/pages/about.md    the About page

Poems are plain text: one line per line, a blank line between stanzas.
Leading spaces indent a line. A line containing only  * * *  is a section break.
[[TODO: something]] leaves a visible placeholder; the build lists any that remain.
"""
import datetime as dt
import html
import json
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
_site_url = [""]


# ------------------------------------------------------------------ text

def _todos(text):
    def span(m):
        TODOS.append((_source[0], m.group(1).strip()))
        return f'<span class="todo">{m.group(1).strip() or "…"}</span>'
    return TODO_RE.sub(span, text)


def _mark_external(text):
    """Links that leave the site get a small arrow and a screen-reader note."""
    def mark(m):
        attrs, label = m.group(1), m.group(2)
        href = re.search(r'href="([^"]+)"', attrs).group(1)
        if not href.startswith("http") or href.startswith(_site_url[0] or "\0"):
            return m.group(0)
        return (f'<a{attrs} class="ext">{label}&#8288;<span class="ext-mark" aria-hidden="true">↗</span>'
                f'<span class="sr-only"> (external link)</span></a>')
    return re.sub(r'<a( [^>]*href="[^"]+"[^>]*)>(.*?)</a>', mark, text, flags=re.S)


def render_md(text, inline=False):
    if not text:
        return Markup("")
    out = markdown.markdown(str(text), extensions=["smarty"])
    if inline and out.startswith("<p>") and out.endswith("</p>") and out.count("<p>") == 1:
        out = out[3:-4]
    return Markup(_mark_external(_todos(out)))


def render_poem(text):
    """Plain text -> stanzas and lines. Line breaks and indentation are kept exactly."""
    parts = []
    for st in re.split(r"\n[ \t]*\n", text.strip("\n")):
        if st.strip() in ("* * *", "***", "~"):
            parts.append('<hr class="break">')
            continue
        lines = []
        for raw in st.split("\n"):
            raw = raw.rstrip()
            indent = len(raw) - len(raw.lstrip(" "))
            body = render_md(raw.strip(), inline=True) if raw.strip() else ""
            style = f' style="--indent:{indent}"' if indent else ""
            lines.append(f'<span class="line"{style}>{body}</span>')
        parts.append('<p class="stanza">' + "\n".join(lines) + "</p>")
    return Markup("\n".join(parts))


def plain(text):
    text = TODO_RE.sub("", str(text or ""))
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>]", "", text)).strip()


# ------------------------------------------------------------------ content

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
        lines = [l.strip() for l in body.splitlines() if l.strip() and l.strip() != "* * *"]
        meta.update(slug=p.stem, body=body, kind=kind, url=f"{name}/{p.stem}.html",
                    source=f"content/{name}/{p.name}", first_line=plain(lines[0]) if lines else "",
                    line_count=len(lines))
        items.append(meta)
    return items


# ------------------------------------------------------------------ build

def build():
    TODOS.clear()
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT)

    site = yaml.safe_load((CONTENT / "site.yml").read_text(encoding="utf-8"))
    site["base_url"] = (site.get("base_url") or "").rstrip("/")
    site["built"] = dt.date.today()
    _site_url[0] = site["base_url"]

    poems = load_dir("poems", "poem")
    order = site.get("order", "newest")
    if order == "newest":
        poems.sort(key=lambda p: p["date"] or dt.date.min, reverse=True)
    elif order == "oldest":
        poems.sort(key=lambda p: p["date"] or dt.date.max)
    else:
        poems.sort(key=lambda p: (p.get("position", 999), p["title"]))
    others = load_dir("anthology", "anthology")
    others.sort(key=lambda p: (str(p.get("author", "")).split()[-1:], p["title"]))
    elsewhere = (yaml.safe_load((CONTENT / "elsewhere.yml").read_text(encoding="utf-8")) or {}).get("items") or []
    about_meta, about = front_matter(CONTENT / "pages" / "about.md")

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["md"] = lambda t: render_md(t, inline=True)
    env.filters["mdblock"] = render_md
    env.filters["plain"] = plain
    env.filters["year"] = lambda d: str(d.year) if d else ""
    env.filters["tojson_safe"] = lambda o: Markup(json.dumps(o, ensure_ascii=False).replace("</", "<\\/"))
    common = dict(site=site, poems=poems, others=others, elsewhere=elsewhere)
    pages = []

    def write(path, template, source, title, description, og_type="website", ld=None, **ctx):
        _source[0] = source
        canonical = site["base_url"] + "/" + ("" if path == "index.html" else path)
        meta = dict(title=title, description=plain(description), canonical=canonical, og_type=og_type, ld=ld)
        out = env.get_template(template).render(root="../" * path.count("/"), meta=meta, path=path,
                                                **common, **ctx)
        (OUT / path).parent.mkdir(parents=True, exist_ok=True)
        (OUT / path).write_text(out, encoding="utf-8")
        pages.append(canonical)

    person = {"@type": "Person", "name": site["name"], "url": site["research_url"]}
    write("index.html", "index.html", "content/site.yml + content/elsewhere.yml",
          title=f"{site['name']}: poems", description=site["description"],
          ld={"@context": "https://schema.org", "@type": "CollectionPage", "name": f"{site['name']}: poems",
              "url": site["base_url"] + "/", "author": person, "inLanguage": site.get("lang", "en")},
          section="home")
    write("about.html", "page.html", "content/pages/about.md", title=f"About · {site['name']}",
          description=about_meta.get("description", site["description"]), page=about_meta, body=about,
          section="about")

    for group in (poems, others):
        for i, p in enumerate(group):
            _source[0] = p["source"]
            poem_html = render_poem(p["body"])
            note_html = render_md(p.get("note"))
            if p["kind"] == "poem":
                desc = (f"“{p['title']}”, a poem by {site['name']}" + (f" ({p['date'].year})" if p["date"] else "")
                        + (f". It begins: “{p['first_line']}”" if p["first_line"] else "") + ".")
                author = person
            else:
                desc = (f"“{p['title']}” by {p['author']}" + (f" ({p['year']})" if p.get("year") else "")
                        + ", in a short reading list kept by " + site["name"] + ".")
                author = {"@type": "Person", "name": p["author"]}
            ld = {"@context": "https://schema.org", "@type": "CreativeWork", "genre": "Poetry",
                  "name": p["title"], "author": author, "url": f"{site['base_url']}/{p['url']}",
                  "inLanguage": site.get("lang", "en")}
            if p["kind"] == "poem" and p["date"]:
                ld["dateCreated"] = str(p["date"].year)
            if p.get("year"):
                ld["datePublished"] = str(p["year"])
            pair = next((e for e in elsewhere if e.get("pair") == p["slug"]), None)
            write(p["url"], "poem.html", p["source"],
                  title=(f"{p['title']} · {site['name']}" if p["kind"] == "poem"
                         else f"{p['title']}, by {p['author']} · {site['name']}"),
                  description=desc, og_type="article", ld=ld, poem=p, poem_html=poem_html,
                  note_html=note_html, pair=pair, section="mine" if p["kind"] == "poem" else "others",
                  prev=group[i - 1] if i > 0 else None, next=group[i + 1] if i + 1 < len(group) else None)

    # RSS: your poems, with full text, so new ones can be read in a feed reader.
    def rfc822(d):
        return format_datetime(dt.datetime.combine(d or site["built"], dt.time(12), dt.timezone.utc))
    items = ""
    for p in poems[:50]:
        _source[0] = p["source"]
        body = str(render_poem(p["body"])).replace("]]>", "]]&gt;")
        items += (f"<item><title>{html.escape(p['title'])}</title><link>{site['base_url']}/{p['url']}</link>"
                  f"<guid isPermaLink=\"true\">{site['base_url']}/{p['url']}</guid>"
                  f"<pubDate>{rfc822(p.get('published') and as_date(p['published']) or p['date'])}</pubDate>"
                  f"<dc:creator>{html.escape(site['name'])}</dc:creator>"
                  f"<description>{html.escape(p['first_line'])}</description>"
                  f"<content:encoded><![CDATA[{body}]]></content:encoded></item>")
    (OUT / "feed.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
        'xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<channel><title>{html.escape(site['name'])}: poems</title><link>{site['base_url']}/</link>"
        f'<atom:link href="{site["base_url"]}/feed.xml" rel="self" type="application/rss+xml"/>'
        f"<description>{html.escape(site['description'])}</description><language>{site.get('lang', 'en')}</language>"
        f"<lastBuildDate>{rfc822(site['built'])}</lastBuildDate>{items}</channel></rss>\n", encoding="utf-8")
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in pages) + "</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {site['base_url']}/sitemap.xml\n",
                                    encoding="utf-8")

    print(f"Built {OUT}/  ({len(poems)} of your poems, {len(others)} by others, {len(pages)} pages)")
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
