# Poems — Benedick Andrade

A small static poetry site: plain text poems in, quiet HTML out. No JavaScript.
Same approach as the research site: Markdown/YAML content, one Python build script, GitHub Pages.

```
content/site.yml          title, intro, headings, links, ordering
content/poems/*.md        your poems, one file each
content/anthology/*.md    poems by others, in full (public domain only)
content/elsewhere.yml     poems by others still in copyright: links + your note
content/pages/about.md    the About page
templates/  static/       layout, CSS, EB Garamond (OFL)
build.py                  content + templates -> _site/
```

## Add a poem

Copy `content/poems/_template.md` to `content/poems/some-title.md` (the filename becomes the URL),
set `title` and `date`, and write the poem as plain text:

- one line per line; a blank line between stanzas
- leading spaces indent a line (kept exactly)
- `*italics*` work; straight quotes become curly ones
- a line `* * *` makes a section break
- optional: `place`, `epigraph`, `note` (an afterword), `hidden: true`

Delete `content/poems/untitled.md` once you've added a real poem.

## Add someone else's poem

- **Public domain** (in general, published before 1929 — check for the specific poem): add a file to
  `content/anthology/` with `author`, `year`, `source_url`, `source_label`, `public_domain: true` and the full text.
- **Still in copyright:** don't paste the text. Add a link and your note to `content/elsewhere.yml`.

## Build, preview, deploy

```bash
pip install -r requirements.txt
python build.py --serve      # http://localhost:8000
```

`[[TODO: …]]` placeholders show up highlighted and are listed by the build.

Deploy: push this folder to a GitHub repository (e.g. `poems`), then **Settings → Pages → Source:
GitHub Actions**. The site appears at `https://bmandrade.github.io/poems/`. If you name the repository
differently, change `base_url` in `content/site.yml`.

The build also writes `feed.xml` (RSS of your poems), `sitemap.xml` and `robots.txt`.
