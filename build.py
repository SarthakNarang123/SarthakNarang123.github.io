"""Render the static site from data/projects.json.

Usage:
    python build.py          # rebuild every page, copy figures, report TODOs
    python build.py --og     # also regenerate assets/og.png and the touch icon (needs matplotlib)

Only the standard library is needed for a normal build (Pillow is used, if present, to read
figure sizes). All output paths are relative, so the site works from any host or folder.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "projects.json"
FONTS = ("https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600"
         "&family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;1,400&display=swap")

STATUS_LABEL = {
    "phase-1": "core complete",
    "done": "complete",
    "in-progress": "in progress",
    "planned": "planned",
}
TODOS: list[str] = []


# ---------------------------------------------------------------- helpers
def is_todo(v) -> bool:
    return v is None or v == "" or (isinstance(v, str) and v.strip().upper().startswith("TODO"))


def esc(s: str) -> str:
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


def img_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


# ---------------------------------------------------------------- page shell
THEME_BOOT = ("<script>try{var t=localStorage.getItem('theme');"
              "if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>")


def page(*, rel: str, path: str, title: str, description: str, body: str, nav: str | None,
         site: dict, og_image: str | None = None, og_type: str = "website", show_name: bool = True) -> str:
    url = site["url"].rstrip("/") + "/" + path
    og = og_image or site["url"].rstrip("/") + "/assets/og.png"
    full_title = title if title == site["name"] else f"{title} · {site['name']}"
    links = [("projects/", "Projects", "projects"), ("writing/", "Writing", "writing")]
    navhtml = "".join(
        f'<a href="{rel}{href}"{" aria-current=\"page\"" if key == nav else ""}>{label}</a>'
        for href, label, key in links)
    name = f'<a class="home" href="{rel}">{esc(site["name"])}</a>' if show_name else ""
    year = date.today().year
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
<span>© {year} {esc(site['name'])}</span>
<span><a href="{esc(site['links'][0]['url'])}">GitHub</a> · <a href="{rel}projects/">Projects</a> · <a href="{rel}writing/">Writing</a></span>
</footer>
<script src="{rel}assets/js/theme.js" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------- components
def status_pill(status: str) -> str:
    return f'<span class="status {esc(status)}">{esc(STATUS_LABEL.get(status, status))}</span>'


def site_links(site: dict) -> str:
    items = []
    for ln in site["links"]:
        url, label = ln["url"], ln["label"]
        if is_todo(url):
            note_todo("site.links", f"{label} ({ln.get('note', url)})")
            items.append(f'<li>{esc(label)} <span class="todo" title="Not added yet">{esc(url)}</span></li>')
        elif ln.get("kind") == "email":
            items.append(f'<li><a href="mailto:{esc(url)}">{esc(url)}</a></li>')
        else:
            items.append(f'<li><a href="{esc(url)}">{esc(label)}</a></li>')
    return f'<ul class="links">{"".join(items)}</ul>'


def project_row(p: dict, rel: str, detailed: bool) -> str:
    href = f"{rel}projects/{p['slug']}/"
    hl = p.get("highlight")
    metric = (f'<p class="metric"><b>{esc(hl["value"])}</b> {esc(hl["label"])}</p>' if hl else "")
    chips = ""
    if detailed and p.get("tech"):
        chips = '<ul class="chips" aria-label="Tools">' + "".join(f"<li>{esc(t)}</li>" for t in p["tech"]) + "</ul>"
    return f"""<li class="prow">
<div class="meta"><span>{esc(p['domain'])}</span><span>{esc(p['year'])}</span>{status_pill(p['status'])}</div>
<div class="body">
<h3><a href="{href}">{esc(p['title'])}</a><span class="sub">{esc(p['subtitle'])}</span></h3>
<p class="sum">{md(p['summary'])}</p>{metric}{chips}
</div>
</li>"""


def small_list(projects: list[dict]) -> str:
    rows = []
    for p in projects:
        repo = p.get("links", {}).get("repo")
        title = (f'<a href="{esc(repo)}">{esc(p["title"])}</a>' if not is_todo(repo) else esc(p["title"]))
        rows.append(f'<li><span class="t">{title}</span><span class="r">{status_pill(p["status"])}</span>'
                    f'<span class="d">{md(p["summary"])}</span></li>')
    return f'<ul class="clist">{"".join(rows)}</ul>'


def report_link(p: dict, rel: str) -> str:
    url = p.get("links", {}).get("report")
    if is_todo(url):
        return '<span class="status in-progress">in preparation</span>'
    return f'<a href="{esc(url)}">PDF</a>'


def writing_list(flagships: list[dict], rel: str) -> str:
    rows = []
    for p in flagships:
        r = p.get("report") or {}
        pages = "" if is_todo(r.get("pages")) else f" · {esc(r['pages'])} pp"
        rows.append(f'<li><span class="t">{esc(r.get("title", p["title"]))}</span>'
                    f'<span class="r">{report_link(p, rel)}</span>'
                    f'<span class="d">Technical report · <a href="{rel}projects/{p["slug"]}/">{esc(p["title"])}</a>{pages}</span></li>')
    return f'<ul class="clist">{"".join(rows)}</ul>'


# ---------------------------------------------------------------- pages
def build_home(site, flagships, small) -> str:
    rel = ""
    about = "".join(f"<p>{md(x)}</p>" for x in site["about"])
    body = f"""<section class="hero">
<h1>{esc(site['name'])}</h1>
<p class="tagline">{md(site['tagline'])}</p>
{site_links(site)}
</section>

<section aria-labelledby="about">
<h2 id="about" class="section-head">About</h2>
<div class="prose">{about}</div>
</section>

<section aria-labelledby="projects">
<div class="section-head"><h2 id="projects">Projects</h2><a href="projects/">All projects →</a></div>
<ul class="plist">{''.join(project_row(p, rel, False) for p in flagships)}</ul>
</section>

<section aria-labelledby="smaller">
<div class="section-head"><h2 id="smaller">Smaller projects</h2></div>
{small_list(small)}
</section>

<section aria-labelledby="writing">
<div class="section-head"><h2 id="writing">Writing</h2><a href="writing/">All writing →</a></div>
{writing_list(flagships, rel)}
</section>"""
    return page(rel=rel, path="", title=site["name"], description=site["description"], body=body,
                nav=None, site=site, show_name=False)


def build_projects_index(site, flagships, small) -> str:
    rel = "../"
    body = f"""<section class="phead">
<h1 style="font-family:var(--font-sans)">Projects</h1>
<p class="lede">Six flagship projects, each a public repo with tests, a script behind every number, and a technical report. Smaller projects are below.</p>
</section>
<section aria-label="Flagship projects">
<ul class="plist">{''.join(project_row(p, rel, True) for p in flagships)}</ul>
</section>
<section aria-labelledby="smaller">
<div class="section-head"><h2 id="smaller">Smaller projects</h2></div>
{small_list(small)}
</section>"""
    return page(rel=rel, path="projects/", title="Projects", body=body, nav="projects", site=site,
                description="Projects by Sarthak Narang across ML, quantitative finance, DSP, quantum simulation and RL.")


def build_writing(site, flagships) -> str:
    rel = "../"
    body = f"""<section class="phead">
<h1 style="font-family:var(--font-sans)">Writing</h1>
<p class="lede">Each flagship project gets a technical report (25-40 pages: background and derivations, system design, experiments with error bars, ablations, failure analysis, and reproduction commands) and a one-page summary.</p>
</section>
<section aria-labelledby="reports">
<div class="section-head"><h2 id="reports">Technical reports</h2></div>
{writing_list(flagships, rel)}
</section>"""
    return page(rel=rel, path="writing/", title="Writing", body=body, nav="writing", site=site,
                description="Technical reports by Sarthak Narang, one per project.")


def copy_figure(p: dict, fig: dict, i: int) -> tuple[str, tuple[int, int] | None] | None:
    src = (ROOT / fig["src"]).resolve()
    dest_dir = ROOT / "assets" / "img" / p["slug"]
    dest = dest_dir / Path(fig["src"]).name
    if src.exists():
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or src.stat().st_mtime > dest.stat().st_mtime:
            shutil.copy2(src, dest)
    if not dest.exists():
        note_todo(p["slug"], f"figure {i} missing: {fig['src']}")
        return None
    return f"assets/img/{p['slug']}/{dest.name}", img_size(dest)


def build_project(site, p) -> tuple[str, str | None]:
    rel = "../../"
    slug, wip = p["slug"], p["status"] in ("in-progress", "planned")
    links = p.get("links", {})
    btns = []
    for key, label in (("repo", "Code on GitHub"), ("report", "Technical report"), ("onepager", "One-pager")):
        url = links.get(key)
        if is_todo(url):
            note_todo(slug, f"links.{key}")
            btns.append(f'<span class="btn off" aria-disabled="true">{label} <small>soon</small></span>')
        else:
            cls = "btn primary" if key == "repo" else "btn"
            btns.append(f'<a class="{cls}" href="{esc(url)}">{label}</a>')

    facts = [("Area", esc(p["domain"])), ("Year", esc(p["year"])), ("Status", status_pill(p["status"]))]
    if p.get("tech"):
        facts.append(("Stack", esc(", ".join(p["tech"]))))
    factshtml = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)

    sections: list[tuple[str, str]] = []
    if p.get("problem"):
        sections.append(("Problem", '<div class="prose">' + "".join(f"<p>{md(x)}</p>" for x in p["problem"]) + "</div>"))
    if p.get("approach"):
        sections.append(("Approach", '<div class="prose">' + "".join(f"<p>{md(x)}</p>" for x in p["approach"]) + "</div>"))

    pipe = p.get("pipeline") or []
    diag = p.get("diagram")
    if pipe or not is_todo(diag):
        inner = ""
        if not is_todo(diag):
            inner = f'<figure><div class="plate"><img src="{rel}{esc(diag)}" alt="System diagram for {esc(p["title"])}" loading="lazy"></div></figure>'
        else:
            note_todo(slug, "diagram (detailed system diagram image)")
            stages = "".join(f'<li><div class="stage"><b>{esc(s["label"])}</b><span>{esc(s.get("detail", ""))}</span></div></li>'
                             for s in pipe)
            inner = f'<ol class="pipe">{stages}</ol>'
            if wip:
                inner += '<p class="pipe-note">Planned pipeline; it will be replaced by the final system diagram.</p>'
        sections.append(("System", inner))

    results = p.get("results") or []
    if results:
        rows = "".join(
            f'<tr><td>{md(r["what"])}<span class="src">{esc(r["source"])}</span></td><td class="v">{esc(r["value"])}</td>'
            f'<td><span class="tag {esc(r["data"])}">{esc(r["data"])}</span></td></tr>'
            for r in results)
        note = f'<p class="table-note">{md(p["results_note"])}</p>' if p.get("results_note") else ""
        sections.append(("Key results", f'<div class="wide"><div class="table-wrap"><table class="results">'
                         f'<thead><tr><th scope="col">Measurement <span class="th-sub">· source file</span></th><th scope="col">Result</th>'
                         f'<th scope="col">Data</th></tr></thead>'
                         f'<tbody>{rows}</tbody></table></div>{note}</div>'))
    elif not wip:
        note_todo(slug, "results table is empty")

    og_image = None
    figs = []
    for i, f in enumerate(p.get("figures") or [], 1):
        got = copy_figure(p, f, i)
        if not got:
            continue
        path, size = got
        if og_image is None:
            og_image = site["url"].rstrip("/") + "/" + path
        wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
        lazy = "" if i == 1 else ' loading="lazy"'
        figs.append(f'<figure><div class="plate"><img src="{rel}{path}" alt="{esc(f["alt"])}"{wh}{lazy} decoding="async"></div>'
                    f'<figcaption><b>Fig. {i}</b>{md(f["caption"])}</figcaption></figure>')
    if figs:
        sections.append(("Figures", f'<div class="figs wide">{"".join(figs)}</div>'))

    if p.get("learned"):
        sections.append(("What I learned", "<ul>" + "".join(f"<li>{md(x)}</li>" for x in p["learned"]) + "</ul>"))
    if p.get("limitations"):
        sections.append(("Limitations", "<ul>" + "".join(f"<li>{md(x)}</li>" for x in p["limitations"]) + "</ul>"))

    notice = ""
    if wip:
        notice = ('<p class="notice">This project is in progress. The write-up, results and figures will appear '
                  'here once there are measured numbers to report.</p>')

    secs = "".join(
        f'<section aria-labelledby="s{n}"><h2 id="s{n}"><span class="n">{n:02d}</span>{t}</h2>{c}</section>'
        for n, (t, c) in enumerate(sections, 1))
    body = f"""<p class="crumbs"><a href="{rel}projects/">Projects</a> / {esc(p['title'])}</p>
<section class="phead">
<h1>{esc(p['title'])}</h1>
<p class="sub">{esc(p['subtitle'])}</p>
<dl class="facts">{factshtml}</dl>
<div class="actions">{''.join(btns)}</div>
</section>
<section><p class="lede">{md(p['summary'])}</p></section>
{f'<section>{notice}</section>' if notice else ''}
<div class="article">{secs}</div>"""
    html_ = page(rel=rel, path=f"projects/{slug}/", title=p["title"], description=f"{p['subtitle']}. {p['summary']}",
                 body=body, nav="projects", site=site, og_image=og_image, og_type="article")
    return html_, og_image


def build_404(site) -> str:
    body = """<section class="phead"><h1 style="font-family:var(--font-sans)">Page not found</h1>
<p class="lede">That page doesn't exist. Try the <a href="/">home page</a> or the <a href="/projects/">project list</a>.</p></section>"""
    # GitHub Pages serves 404.html at any depth, so this page uses root-absolute paths.
    return page(rel="/", path="404.html", title="Not found", body=body, nav=None, site=site,
                description="Page not found.")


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
    small = [p for p in projects if p["tier"] != "flagship"]

    if "--og" in sys.argv or not (ROOT / "assets" / "og.png").exists():
        make_og(site)

    write("index.html", build_home(site, flagships, small))
    write("projects/index.html", build_projects_index(site, flagships, small))
    write("writing/index.html", build_writing(site, flagships))
    write("404.html", build_404(site))
    urls = ["", "projects/", "writing/"]
    for p in flagships:
        html_, _ = build_project(site, p)
        write(f"projects/{p['slug']}/index.html", html_)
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
