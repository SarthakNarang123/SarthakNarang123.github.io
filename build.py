"""Render the static site from data/projects.json.

Usage:
    python build.py          # rebuild every page, copy figures and PDFs, report TODOs
    python build.py --og     # also regenerate assets/og.png and the touch icon (needs matplotlib)

Needs Pillow (figures are resized and saved as WebP). If PyMuPDF (`fitz`) is importable, the
first page of each one-pager PDF is rendered as a preview image; otherwise existing previews
are kept. All output paths are relative, so the site works from any host or folder.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "projects.json"
FONTS = ("https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600"
         "&family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;1,400&display=swap")
KATEX = "https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/"
FIG_MAX_W = 1400
STATUS_LABEL = {"done": "complete", "phase-1": "phase 1 complete", "in-progress": "in progress", "planned": "planned"}
TODOS: list[str] = []


# ---------------------------------------------------------------- helpers
def is_todo(v) -> bool:
    return v is None or v == "" or (isinstance(v, str) and v.strip().upper().startswith("TODO"))


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def md(s: str) -> str:
    """Escape, then apply a tiny inline-markdown subset: `code`, **bold**, [text](url)."""
    out = esc(s)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', out)
    return out


def note_todo(where: str, what: str) -> None:
    TODOS.append(f"{where}: {what}")


def paras(items) -> str:
    return '<div class="prose">' + "".join(f"<p>{md(x)}</p>" for x in items) + "</div>"


def bullets(items) -> str:
    return "<ul>" + "".join(f"<li>{md(x)}</li>" for x in items) + "</ul>"


def href(url: str, rel: str) -> str:
    """External URLs pass through; site-relative paths get the page's prefix."""
    return url if re.match(r"^[a-z]+:", url) else rel + url


# ---------------------------------------------------------------- assets
def copy_image(src_rel: str, slug: str, name: str | None = None) -> tuple[str, tuple[int, int]] | None:
    """Copy a figure into assets/img/<slug>/ as WebP, at most FIG_MAX_W wide."""
    src = (ROOT / src_rel).resolve()
    dest = ROOT / "assets" / "img" / slug / ((name or Path(src_rel).stem) + ".webp")
    if src.exists() and (not dest.exists() or src.stat().st_mtime > dest.stat().st_mtime):
        dest.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            im = im.convert("RGB")
            if im.width > FIG_MAX_W:
                im = im.resize((FIG_MAX_W, round(im.height * FIG_MAX_W / im.width)), Image.LANCZOS)
            im.save(dest, "WEBP", quality=86, method=6)
    if not dest.exists():
        note_todo(slug, f"image missing: {src_rel}")
        return None
    with Image.open(dest) as im:
        return f"assets/img/{slug}/{dest.name}", im.size


def copy_file(src_rel: str, dest_rel: str) -> bool:
    src, dest = (ROOT / src_rel).resolve(), ROOT / dest_rel
    if src.exists() and (not dest.exists() or src.stat().st_mtime > dest.stat().st_mtime):
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    return dest.exists()


def onepager_preview(p: dict) -> tuple[str, tuple[int, int]] | None:
    """Render page 1 of the project's one-pager PDF (local copy in the repo) to a small WebP."""
    src = p.get("onepager_pdf")
    if not src:
        return None
    pdf = (ROOT / src).resolve()
    dest = ROOT / "assets" / "img" / p["slug"] / "onepager.webp"
    if pdf.exists() and (not dest.exists() or pdf.stat().st_mtime > dest.stat().st_mtime):
        try:
            import fitz  # PyMuPDF
            pix = fitz.open(pdf)[0].get_pixmap(dpi=80)
            dest.parent.mkdir(parents=True, exist_ok=True)
            Image.frombytes("RGB", (pix.width, pix.height), pix.samples).save(dest, "WEBP", quality=82, method=6)
        except ImportError:
            pass
    if not dest.exists():
        return None
    with Image.open(dest) as im:
        return f"assets/img/{p['slug']}/onepager.webp", im.size


def img(path: str, size, alt: str, rel: str, lazy: bool = True) -> str:
    wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
    return f'<img src="{rel}{path}" alt="{esc(alt)}"{wh}{" loading=\"lazy\"" if lazy else ""} decoding="async">'


# ---------------------------------------------------------------- page shell
THEME_BOOT = ("<script>try{var t=localStorage.getItem('theme');"
              "if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>")
KATEX_HEAD = f'<link rel="stylesheet" href="{KATEX}katex.min.css">'
KATEX_TAIL = (f'<script src="{KATEX}katex.min.js" defer></script>'
              "<script>addEventListener('DOMContentLoaded',function(){if(!window.katex)return;"
              "document.querySelectorAll('.eq[data-tex]').forEach(function(e){try{katex.render(e.dataset.tex,e,"
              "{displayMode:true,throwOnError:false});e.classList.add('ok')}catch(x){}})});</script>")


def page(*, rel, path, title, description, body, nav, site, og_image=None, og_type="website",
         show_name=True, math=False) -> str:
    url = site["url"].rstrip("/") + "/" + path
    og = og_image or site["url"].rstrip("/") + "/assets/og.png"
    full_title = title if title == site["name"] else f"{title} · {site['name']}"
    links = [("projects/", "Projects", "projects"), ("writing/", "Research", "writing")]
    navhtml = "".join(f'<a href="{rel}{h}"{" aria-current=\"page\"" if k == nav else ""}>{lbl}</a>' for h, lbl, k in links)
    name = f'<a class="home" href="{rel}">{esc(site["name"])}</a>' if show_name else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(url)}">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#fbfcfd" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0d1117" media="(prefers-color-scheme: dark)">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{esc(site['name'])}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{esc(og)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(full_title)}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{esc(og)}">
<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{rel}assets/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
{KATEX_HEAD if math else ""}
<link rel="stylesheet" href="{rel}assets/css/site.css">
{THEME_BOOT}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="bar">
{name}<nav aria-label="Site">{navhtml}</nav>
<button class="theme-btn" type="button" aria-label="Change color theme"></button>
</header>
<main id="main" class="wrap">
{body}
</main>
<footer>
<span>© {date.today().year} {esc(site['name'])}</span>
<span><a href="{esc(site['links'][0]['url'])}">GitHub</a> · <a href="{rel}projects/">Projects</a> · <a href="{rel}writing/">Research</a> · <a href="{rel}{esc(site['portfolio_pdf'])}">Portfolio PDF</a></span>
</footer>
<script src="{rel}assets/js/theme.js" defer></script>
{KATEX_TAIL if math else ""}
</body>
</html>
"""


# ---------------------------------------------------------------- components
def status_pill(status: str) -> str:
    return f'<span class="status {esc(status)}">{esc(STATUS_LABEL.get(status, status))}</span>'


def site_links(site: dict, rel: str) -> str:
    items = []
    for ln in site["links"]:
        url, label = ln["url"], ln["label"]
        if is_todo(url):
            note_todo("site.links", f"{label} ({ln.get('note', url)})")
            items.append(f'<li>{esc(label)} <span class="todo" title="Not added yet">{esc(url)}</span></li>')
        elif ln.get("kind") == "email":
            items.append(f'<li><a href="mailto:{esc(url)}">{esc(url)}</a></li>')
        else:
            items.append(f'<li><a href="{esc(href(url, rel))}">{esc(label)}</a></li>')
    return f'<ul class="links">{"".join(items)}</ul>'


def project_row(p: dict, rel: str, detailed: bool) -> str:
    hl = p.get("highlight")
    metric = f'<p class="metric"><b>{esc(hl["value"])}</b> {esc(hl["label"])}</p>' if hl else ""
    chips = ""
    if detailed and p.get("tech"):
        chips = '<ul class="chips" aria-label="Tools">' + "".join(f"<li>{esc(t)}</li>" for t in p["tech"]) + "</ul>"
    return f"""<li class="prow">
<div class="meta"><span>{esc(p['domain'])}</span><span>{esc(p['year'])}</span>{status_pill(p['status'])}</div>
<div class="body">
<h3><a href="{rel}projects/{p['slug']}/">{esc(p['title'])}</a><span class="sub">{esc(p['subtitle'])}</span></h3>
<p class="sum">{md(p['summary'])}</p>{metric}{chips}
</div>
</li>"""


def doc_links(p: dict) -> list[str]:
    out, links = [], p.get("links", {})
    for key, label in (("repo", "code"), ("report", "report"), ("onepager", "one-pager")):
        if not is_todo(links.get(key)):
            out.append(f'<a href="{esc(links[key])}">{label}</a>')
    return out


def small_list(projects: list[dict]) -> str:
    rows = []
    for p in projects:
        hl = p.get("highlight")
        metric = f' <span class="hl"><b>{esc(hl["value"])}</b> {esc(hl["label"])}</span>' if hl else ""
        ln = doc_links(p)
        right = " · ".join(ln) if ln else status_pill(p["status"])
        rows.append(f'<li><span class="t">{esc(p["title"])} <span class="st">{esc(p["subtitle"])}</span></span>'
                    f'<span class="r">{right}</span><span class="d">{md(p["summary"])}{metric}</span></li>')
    return f'<ul class="clist">{"".join(rows)}</ul>'


def research_list(projects: list[dict], site: dict, rel: str) -> str:
    rows = [f'<li><span class="t">{esc(site["portfolio_title"])}</span>'
            f'<span class="r"><a href="{rel}{esc(site["portfolio_pdf"])}">PDF</a></span>'
            f'<span class="d">All projects in one document{" · " + esc(site["portfolio_note"]) if site.get("portfolio_note") else ""}</span></li>']
    for p in projects:
        r = p.get("report")
        if not r:
            continue
        url = p.get("links", {}).get("report")
        right = (f'<a href="{esc(url)}">PDF</a>' if not is_todo(url)
                 else '<span class="status in-progress">coming soon</span>')
        pages = "" if is_todo(r.get("pages")) else f" · {esc(r['pages'])} pages"
        link = (f'<a href="{rel}projects/{p["slug"]}/">{esc(p["title"])}</a>' if p["tier"] == "flagship"
                else esc(p["title"]))
        rows.append(f'<li><span class="t">{esc(r["title"])}</span><span class="r">{right}</span>'
                    f'<span class="d">Technical report · {link}{pages}</span></li>')
    return f'<ul class="clist">{"".join(rows)}</ul>'


# ---------------------------------------------------------------- pages
def build_home(site, flagships, featured, small, all_projects) -> str:
    rel = ""
    feat = ""
    if featured:
        feat = f"""<section aria-labelledby="earlier">
<div class="section-head"><h2 id="earlier">Earlier project</h2></div>
<ul class="plist">{''.join(project_row(p, rel, False) for p in featured)}</ul>
</section>"""
    body = f"""<section class="hero">
<h1>{esc(site['name'])}</h1>
<p class="tagline">{md(site['tagline'])}</p>
{site_links(site, rel)}
</section>

<section aria-labelledby="about">
<h2 id="about" class="section-head">About</h2>
{paras(site['about'])}
</section>

<section aria-labelledby="projects">
<div class="section-head"><h2 id="projects">Projects</h2><a href="projects/">Details →</a></div>
<ul class="plist">{''.join(project_row(p, rel, False) for p in flagships)}</ul>
</section>
{feat}
<section aria-labelledby="smaller">
<div class="section-head"><h2 id="smaller">Smaller projects</h2></div>
{small_list(small)}
</section>

<section aria-labelledby="research">
<div class="section-head"><h2 id="research">Research / technical reports</h2><a href="writing/">All →</a></div>
{research_list(all_projects, site, rel)}
</section>"""
    return page(rel=rel, path="", title=site["name"], description=site["description"], body=body,
                nav=None, site=site, show_name=False)


def build_projects_index(site, flagships, featured, small) -> str:
    rel = "../"
    body = f"""<section class="phead">
<h1 class="plain">Projects</h1>
<p class="lede">Six flagship projects, each a public repo with tests, a script behind every number, a technical report and a one-page summary. Then a team hackathon project and smaller projects.</p>
</section>
<section aria-label="Flagship projects">
<ul class="plist">{''.join(project_row(p, rel, True) for p in flagships)}</ul>
</section>
<section aria-labelledby="earlier">
<div class="section-head"><h2 id="earlier">Earlier project</h2></div>
<ul class="plist">{''.join(project_row(p, rel, True) for p in featured)}</ul>
</section>
<section aria-labelledby="smaller">
<div class="section-head"><h2 id="smaller">Smaller projects</h2></div>
{small_list(small)}
</section>"""
    return page(rel=rel, path="projects/", title="Projects", body=body, nav="projects", site=site,
                description="Projects by Sarthak Narang across ML, quantitative finance, DSP, quantum simulation and RL.")


def build_writing(site, all_projects) -> str:
    rel = "../"
    body = f"""<section class="phead">
<h1 class="plain">Research</h1>
<p class="lede">Each flagship has a technical report of 25-30 pages: background and derivations, system design, experiments with confidence intervals, ablations, failure analysis, and reproduction commands. The smaller projects have shorter reports.</p>
</section>
<section aria-labelledby="reports">
<div class="section-head"><h2 id="reports">Technical reports</h2></div>
{research_list(all_projects, site, rel)}
</section>"""
    return page(rel=rel, path="writing/", title="Research", body=body, nav="writing", site=site,
                description="Technical reports by Sarthak Narang, one per project.")


def build_project(site, p) -> str:
    rel = "../../"
    slug, wip = p["slug"], p["status"] in ("in-progress", "planned")
    links = p.get("links", {})
    btns = []
    for key, label in (("repo", "Code on GitHub"), ("report", "Technical report"), ("onepager", "One-pager")):
        if key not in links:
            continue
        url = links[key]
        if is_todo(url):
            note_todo(slug, f"links.{key}")
            btns.append(f'<span class="btn off" aria-disabled="true">{label} <small>soon</small></span>')
        else:
            pages = f' <small>{esc(p["report"]["pages"])} pp</small>' if key == "report" and not is_todo(p.get("report", {}).get("pages")) else ""
            cls = "btn primary" if key == "repo" else "btn"
            btns.append(f'<a class="{cls}" href="{esc(href(url, rel))}">{label}{pages}</a>')

    facts = [("Area", esc(p["domain"])), ("Year", esc(p["year"])), ("Status", status_pill(p["status"]))]
    if p.get("role"):
        facts.insert(0, ("Role", esc(p["role"])))
    if p.get("tech"):
        facts.append(("Stack", esc(", ".join(p["tech"]))))
    factshtml = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)

    sections: list[tuple[str, str]] = []
    if p.get("problem"):
        sections.append(("Problem", paras(p["problem"])))
    if p.get("approach"):
        sections.append(("Approach", paras(p["approach"])))

    # System: pipeline flow (from JSON) plus a diagram image when one exists.
    inner = ""
    if p.get("pipeline") and not isinstance(p.get("diagram"), dict):
        inner += '<ol class="pipe">' + "".join(
            f'<li><div class="stage"><b>{esc(s["label"])}</b><span>{esc(s.get("detail", ""))}</span></div></li>'
            for s in p["pipeline"]) + "</ol>"
    d = p.get("diagram")
    if isinstance(d, dict):
        got = copy_image(d["src"], slug, d.get("name"))
        if got:
            inner += (f'<figure><div class="plate">{img(got[0], got[1], d["alt"], rel)}</div>'
                      f'<figcaption>{md(d["caption"])}</figcaption></figure>')
    if inner:
        sections.append(("System", inner))

    if p.get("equations"):
        eqs = "".join(f'<figure class="eqfig"><div class="eq" data-tex="{esc(e["tex"])}">{esc(e["tex"])}</div>'
                      f'<figcaption>{md(e["caption"])}</figcaption></figure>' for e in p["equations"])
        sections.append(("Core equations", f'<div class="eqs">{eqs}</div>'))

    results = p.get("results") or []
    if results:
        rows = "".join(
            f'<tr><td>{md(r["what"])}<span class="src">{esc(r["source"])}</span></td><td class="v">{esc(r["value"])}</td>'
            f'<td><span class="tag {esc(r["data"])}">{esc(r["data"])}</span></td></tr>' for r in results)
        note = f'<p class="table-note">{md(p["results_note"])}</p>' if p.get("results_note") else ""
        sections.append(("Key results", '<div class="wide"><div class="table-wrap"><table class="results">'
                         '<thead><tr><th scope="col">Measurement <span class="th-sub">· source file</span></th>'
                         '<th scope="col">Result</th><th scope="col">Data</th></tr></thead>'
                         f'<tbody>{rows}</tbody></table></div>{note}</div>'))
    elif not wip:
        note_todo(slug, "results table is empty")

    og_image, figs = None, []
    for i, f in enumerate(p.get("figures") or [], 1):
        got = copy_image(f["src"], slug)
        if not got:
            continue
        if og_image is None:
            og_image = site["url"].rstrip("/") + "/" + got[0]
        figs.append(f'<figure><div class="plate">{img(got[0], got[1], f["alt"], rel, lazy=i > 1)}</div>'
                    f'<figcaption><b>Fig. {i}</b>{md(f["caption"])}</figcaption></figure>')
    if figs:
        sections.append(("Figures", f'<div class="figs wide">{"".join(figs)}</div>'))

    if p.get("learned"):
        sections.append(("What I learned", bullets(p["learned"])))
    if p.get("limitations"):
        sections.append(("Limitations", bullets(p["limitations"])))

    prev = onepager_preview(p)
    if prev and not is_todo(links.get("onepager")):
        r = p.get("report") or {}
        rep = ""
        if not is_todo(links.get("report")):
            rep = (f'<p><a href="{esc(links["report"])}"><strong>{esc(r.get("title", "Technical report"))}</strong></a><br>'
                   f'<span class="muted">Technical report{", " + esc(r["pages"]) + " pages" if not is_todo(r.get("pages")) else ""}, PDF</span></p>')
        sections.append(("Documents", f'<div class="docs"><a class="thumb" href="{esc(links["onepager"])}">'
                         f'{img(prev[0], prev[1], "First page of the " + p["title"] + " one-pager", rel)}</a>'
                         f'<div class="prose">{rep}<p><a href="{esc(links["onepager"])}"><strong>One-pager</strong></a><br>'
                         f'<span class="muted">One-page summary with the system diagram and measured results, PDF</span></p></div></div>'))

    notice = ""
    if p.get("notice"):
        notice = f'<section><p class="notice">{md(p["notice"])}</p></section>'

    secs = "".join(f'<section aria-labelledby="s{n}"><h2 id="s{n}"><span class="n">{n:02d}</span>{t}</h2>{c}</section>'
                   for n, (t, c) in enumerate(sections, 1))
    body = f"""<p class="crumbs"><a href="{rel}projects/">Projects</a> / {esc(p['title'])}</p>
<section class="phead">
<h1>{esc(p['title'])}</h1>
<p class="sub">{esc(p['subtitle'])}</p>
<dl class="facts">{factshtml}</dl>
<div class="actions">{''.join(btns)}</div>
</section>
<section><p class="lede">{md(p['summary'])}</p></section>
{notice}
<div class="article">{secs}</div>"""
    return page(rel=rel, path=f"projects/{slug}/", title=p["title"], description=f"{p['subtitle']}. {p['summary']}",
                body=body, nav="projects", site=site, og_image=og_image, og_type="article",
                math=bool(p.get("equations")))


def build_404(site) -> str:
    body = """<section class="phead"><h1 class="plain">Page not found</h1>
<p class="lede">That page doesn't exist. Try the <a href="/">home page</a> or the <a href="/projects/">project list</a>.</p></section>"""
    return page(rel="/", path="404.html", title="Not found", body=body, nav=None, site=site, description="Page not found.")


# ---------------------------------------------------------------- images
def make_og(site) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, paper, blue, muted = "#141a22", "#fbfcfd", "#1f4db3", "#5b6676"
    fig = plt.figure(figsize=(12, 6.3), dpi=100)
    fig.patch.set_facecolor(paper)
    fig.text(0.07, 0.62, site["name"], fontsize=60, weight="bold", color=ink, family="DejaVu Sans")
    fig.text(0.07, 0.50, "UW · ECE + Applied Math", fontsize=26, color=muted, family="DejaVu Sans")
    fig.text(0.07, 0.24, "ML  ·  quant  ·  DSP  ·  quantum  ·  RL", fontsize=22, color=blue, family="DejaVu Sans Mono")
    fig.add_artist(plt.Line2D([0.07, 0.93], [0.38, 0.38], color="#dce2ea", lw=2))
    fig.savefig(ROOT / "assets" / "og.png", facecolor=paper)
    plt.close(fig)

    fig = plt.figure(figsize=(1.8, 1.8), dpi=100)
    fig.patch.set_facecolor(blue)
    fig.text(0.5, 0.5, "SN", fontsize=64, weight="bold", color="white", ha="center", va="center", family="DejaVu Sans")
    fig.savefig(ROOT / "assets" / "apple-touch-icon.png", facecolor=blue)
    plt.close(fig)


# ---------------------------------------------------------------- main
def write(rel_path: str, text: str) -> None:
    out = ROOT / rel_path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    site, projects = data["site"], data["projects"]
    flagships = [p for p in projects if p["tier"] == "flagship"]
    featured = [p for p in projects if p["tier"] == "featured"]
    small = [p for p in projects if p["tier"] == "small"]

    if "--og" in sys.argv or not (ROOT / "assets" / "og.png").exists():
        make_og(site)
    for src, dest in data.get("copy", {}).items():
        if not copy_file(src, dest):
            note_todo("copy", f"{src} -> {dest} (source missing)")

    write("index.html", build_home(site, flagships, featured, small, flagships + small))
    write("projects/index.html", build_projects_index(site, flagships, featured, small))
    write("writing/index.html", build_writing(site, flagships + small))
    write("404.html", build_404(site))
    urls = ["", "projects/", "writing/"]
    for p in flagships + featured:
        write(f"projects/{p['slug']}/index.html", build_project(site, p))
        urls.append(f"projects/{p['slug']}/")
    base = site["url"].rstrip("/")
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{base}/{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")

    print(f"Built {len(urls)} pages + 404.")
    if TODOS:
        print(f"\n{len(TODOS)} TODOs:")
        for t in sorted(set(TODOS)):
            print("  -", t)


if __name__ == "__main__":
    main()
