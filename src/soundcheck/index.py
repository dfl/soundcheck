"""index.html for a run (players, plots, notes, summary) and for an instrument (all runs).

Local files only: relative links, no external resources, so a run folder can be copied or
zipped and still opens.
"""
import html
import json
import os
import re
import subprocess

from .runs import inst_dir, load, ordered_roles, runs_of

LIGHT = "--bg:#fafafa;--fg:#1f2328;--muted:#57606a;--line:#d0d7de;--panel:#fff;--code:#f0f2f4;--accent:#0969da;--on:#1f2328;--onfg:#fff;color-scheme:light"
DARK = "--bg:#0f1115;--fg:#e6e8eb;--muted:#9aa4af;--line:#30363d;--panel:#171a20;--code:#1f242c;--accent:#58a6ff;--on:#e6e8eb;--onfg:#0f1115;color-scheme:dark"
CSS = f"""
:root{{{LIGHT}}}
@media (prefers-color-scheme: dark){{:root:not([data-theme=light]){{{DARK}}}}}
:root[data-theme=dark]{{{DARK}}}
body{{font:15px/1.45 -apple-system,system-ui,sans-serif;max-width:1500px;margin:24px auto;padding:0 20px;color:var(--fg);background:var(--bg)}}
a{{color:var(--accent)}}
h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:17px;margin:28px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}}
.meta{{color:var(--muted);font-size:13px}} .dirty{{color:#bf3989}}
.players{{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:8px 18px}}
.players label{{display:flex;flex-direction:column;gap:4px;font-size:13px}}
details.sec>summary{{list-style:none;cursor:pointer}} details.sec>summary::-webkit-details-marker{{display:none}}
details.sec>summary h2::before{{content:"\\25B8";display:inline-block;width:1em;color:var(--muted);transition:transform .12s}}
details.sec[open]>summary h2::before{{transform:rotate(90deg)}}
audio{{width:100%;height:32px}}
.plot{{margin:14px 0}} .plot img{{max-width:100%;border:1px solid var(--line);background:#fff}} .plot a{{color:inherit}}
table{{border-collapse:collapse;font-size:13px;margin:8px 0}} td,th{{border:1px solid var(--line);padding:3px 8px;text-align:left}}
th{{background:var(--code)}} code,pre{{font:12px ui-monospace,Menlo,monospace;background:var(--code);border-radius:3px}}
pre{{padding:8px;overflow:auto}} details{{margin:24px 0}} summary{{cursor:pointer;font-weight:600}}
.runs{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}}
.run{{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px;text-decoration:none;color:inherit}}
.run img{{width:100%;height:150px;object-fit:cover;object-position:left top;background:#111;display:block;margin-bottom:6px}}
.run .noimg{{height:150px;background:var(--code);margin-bottom:6px}} .star{{color:#bf8700}}
#theme{{position:fixed;top:12px;right:16px;font:12px -apple-system,system-ui,sans-serif;padding:3px 10px;border:1px solid var(--line);border-radius:12px;background:var(--panel);color:var(--muted);cursor:pointer}}
"""
# Set before first paint (no flash); the button cycles auto -> light -> dark, remembered across pages.
THEME_HEAD = ("<script>(()=>{const t=localStorage.getItem('soundcheck-theme');"
              "if(t&&t!=='auto')document.documentElement.dataset.theme=t})()</script>")
THEME_BUTTON = ("<button id=theme title='theme: auto follows the system'></button><script>(()=>{"
                "const b=document.getElementById('theme'),o=['auto','light','dark'];"
                "const set=t=>{localStorage.setItem('soundcheck-theme',t);"
                "t==='auto'?delete document.documentElement.dataset.theme:document.documentElement.dataset.theme=t;b.textContent=t};"
                "set(localStorage.getItem('soundcheck-theme')||'auto');"
                "b.onclick=()=>set(o[(o.indexOf(b.textContent)+1)%3])})()</script>")



def esc(s):
    return html.escape(str(s), quote=True)


def inline(s):
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s))


def markdown(text):
    """The small subset the run files use: headings, bullets, tables, paragraphs, `code`."""
    out, para, table, bullets = [], [], [], []

    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()
        if bullets:
            out.append("<ul>" + "".join(f"<li>{inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()
        if table:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table if not re.fullmatch(r"\|?[\s|:-]+\|?", r.strip())]
            if rows:
                head, body = rows[0], rows[1:]
                out.append("<table><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr>"
                           + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</table>")
            table.clear()

    for line in text.splitlines():
        s = line.rstrip()
        if s.startswith("|"):
            if para or bullets:
                flush()
            table.append(s)
            continue
        if table:
            flush()
        if not s.strip():
            flush()
        elif m := re.match(r"(#{1,4})\s+(.*)", s):
            flush()
            n = min(len(m.group(1)) + 2, 6)
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
        elif s.strip() in ("-", "*"):   # empty bullet from the notes template
            continue
        elif m := re.match(r"\s*[-*]\s+(.*)", s):
            if para:
                flush()
            if m.group(1).strip():
                bullets.append(m.group(1))
        else:
            para.append(s.strip())
    flush()
    return "\n".join(out)


def read(path):
    return open(path).read() if os.path.isfile(path) else ""


def git_line(meta):
    g = meta.get("git") or {}
    if not g.get("sha"):
        return "not in a git repo"
    dirty = ' <span class="dirty">+ uncommitted changes</span>' if g.get("dirty") else ""
    return f"{esc(os.path.basename(g.get('repo', '')))} <code>{esc(g['sha'][:8])}</code> on {esc(g.get('branch', ''))}{dirty}"


def work_links(run):
    items = []
    for sub in ("logs", "dip", "renders", "analysis", "src"):
        d = os.path.join(run, "work", sub)
        if os.path.isdir(d):
            for n in sorted(os.listdir(d)):
                items.append(f'<li><a href="work/{esc(sub)}/{esc(n)}">work/{esc(sub)}/{esc(n)}</a></li>')
    return "<ul>" + "".join(items) + "</ul>" if items else "<p>nothing yet</p>"


HERE = os.path.dirname(__file__)


def play_copy(run, name):
    """24-bit copy for the browser (float32 WAV playback is unreliable); falls back to the original."""
    src = os.path.join(run, f"{name}.wav")
    dst = os.path.join(run, "work", "play", f"{name}.wav")
    if not os.path.isfile(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c:a", "pcm_s24le", dst], check=False)
    return f"work/play/{name}.wav" if os.path.isfile(dst) else f"{name}.wav"


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def plot_axes(run):
    d = os.path.join(run, "work", "axes")
    out = {}
    if os.path.isdir(d):
        for n in os.listdir(d):
            j = load_json(os.path.join(d, n))
            if j and "image" in j:
                out[j["image"]] = j
    return out


def section(name, title, body):
    """A collapsible section; the page remembers which ones you folded."""
    return f"<details class=sec data-sec={name} open><summary><h2>{title}</h2></summary>{body}</details>"


SECTIONS_JS = ("<script>document.querySelectorAll('details.sec').forEach(d=>{const k='soundcheck-sec-'+d.dataset.sec;"
               "if(localStorage.getItem(k)==='closed')d.open=false;"
               "d.addEventListener('toggle',()=>localStorage.setItem(k,d.open?'open':'closed'))})</script>")


def compare_section(run, axes):
    """The Compare panel: one transport, picture and sound switch together (needs dipstik layers)."""
    lay = load_json(os.path.join(run, "work", "layers", "layers.json"))
    if not lay or len(lay.get("files", [])) < 2:
        return ""
    sources, imgs = [], []
    for i, f in enumerate(lay["files"]):
        lab = f["label"]
        src = play_copy(run, lab) if os.path.isfile(os.path.join(run, f"{lab}.wav")) else f"{lab}.wav"
        sources.append({"label": lab, "src": src, "lag": f["lag_s"], "gain_db": f["gain_db"], "file": i, "residue": False})
        imgs.append(f'<img data-k="lay-{i}" src="work/layers/{esc(f["image"])}" alt="{esc(lab)}">')
        if f.get("changes"):
            imgs.append(f'<img data-k="chg-{i}" src="work/layers/{esc(f["changes"])}" alt="changes {esc(lab)}">')
    for i, f in enumerate(lay["files"]):
        res = f.get("residue")
        for r in (res or {}).get("files", []):
            sources.append({"label": f"{f['label']} {r['name']}", "src": f"work/layers/{r['file']}", "lag": 0,
                            "gain_db": None, "file": i, "residue": True, "boost_db": res.get("gain_db")})
            if r.get("image"):
                imgs.append(f'<img data-k="chg-{i}-{esc(r["name"])}" src="work/layers/{esc(r["image"])}" alt="{esc(r["name"])}">')
    data = {**lay, "sources": sources, "axes": axes}
    blob = json.dumps(data).replace("</", "<\\/")
    js = read(os.path.join(HERE, "compare.js"))
    return ('<div id="compare" class=cmp><div class=bar>'
            + '<button class=play title="space">&#9654;</button><span class=views></span><span class=hears></span>'
            + '<button class=alt title="each pass of the loop switches between the two files (key: a)" hidden></button>'
            + '<span class=readout></span></div>'
            + '<div class=view><div class=fax></div><div class=stage-wrap><div class=stage>' + "".join(imgs)
            + '<div class=region></div><div class=playhead></div><div class=ticks></div></div></div></div>'
            + '<div class=legend></div></div>'
            + f'<script type="application/json" id="cmp-data">{blob}</script><script>{js}</script>')


def run_page(run):
    meta = load(run)
    name = os.path.basename(run)
    roles = [r for r in ordered_roles(meta) if os.path.isfile(os.path.join(run, f"{r}.wav"))]
    players = (["listen"] if os.path.isfile(os.path.join(run, "listen.wav")) else []) + roles
    plots = sorted(n for n in os.listdir(run) if re.fullmatch(r"\d\d-[a-z0-9-]+\.png", n))
    axes = plot_axes(run)
    css = CSS + read(os.path.join(HERE, "compare.css"))
    parts = [f"<!doctype html><meta charset=utf-8><title>{esc(meta['inst'])}: {esc(meta['feature'])}</title><style>{css}</style>{THEME_HEAD}{THEME_BUTTON}",
             f'<p class=meta><a href="../index.html">{esc(meta["inst"])}</a> / {esc(name)}</p>',
             f"<h1>{esc(meta['inst'])}: {esc(meta['feature'])}</h1>",
             f"<p class=meta>{esc(meta['created'][:16].replace('T', ' '))} &middot; {git_line(meta)}</p>"]
    notes = read(os.path.join(run, "notes.md"))
    if re.sub(r"(?m)^(#.*|Observed differences.*|\s*-\s*)$", "", notes).strip():   # skip the untouched template
        parts.append(section("notes", "Notes", markdown(re.sub(r"\A#[^\n]*\n", "", notes))))
    compare = compare_section(run, axes)
    if compare:
        parts.append(section("compare", "Compare", compare))
    elif players:   # the Compare panel plays every file; without it, plain players
        parts.append(section("listen", "Listen", "<div class=players>" + "".join(
            f'<label class=player><b>{esc(r)}</b><audio controls preload=none src="{esc(play_copy(run, r))}"></audio></label>'
            for r in players) + "</div>"))
    if plots:
        parts.append(section("plots", "Plots", "".join(
            f'<div class=plot{" data-png=" + chr(34) + esc(p) + chr(34) if compare and p in axes else ""}><a href="{esc(p)}"><img loading=lazy src="{esc(p)}" alt="{esc(p)}"></a></div>' for p in plots)))
    summary = read(os.path.join(run, "summary.md"))
    if summary.strip():
        parts.append(section("summary", "Summary", markdown(re.sub(r"\A#[^\n]*\n", "", summary))))
    rows = []
    for r in roles:
        f = meta["files"].get(r, {})
        how = " ".join(f["render"]) if f.get("render") else f"{f.get('refname') or f.get('source', '')}" + (f" @{f['t0']:g} s" if f.get("t0") else "") + (f", {f['len']:g} s" if f.get("len") else "")
        rows.append(f"<tr><td>{esc(r)}</td><td><code>{esc(how)}</code></td></tr>")
    cmds = "".join(f"<li><code>{esc(' '.join(c['cmd']))}</code> (exit {c['exit']})</li>" for c in meta.get("commands", []))
    parts.append("<details><summary>Sources, commands and settings</summary>"
                 + ("<h3>Files</h3><table>" + "".join(rows) + "</table>" if rows else "")
                 + (f"<h3>Commands</h3><ul>{cmds}</ul>" if cmds else "")
                 + "<h3>work/</h3>" + work_links(run)
                 + f"<h3>work/run.json</h3><pre>{esc(json.dumps(meta, indent=2))}</pre></details>")
    parts.append(SECTIONS_JS)
    with open(os.path.join(run, "index.html"), "w") as fh:
        fh.write("\n".join(parts))


def inst_page(inst):
    d = inst_dir(inst)
    if not os.path.isdir(d):
        return
    cards = []
    for r in runs_of(inst):
        m = load(r)
        n = os.path.basename(r)
        thumb = f'<img loading=lazy src="{esc(n)}/01-stft.png">' if os.path.isfile(os.path.join(r, "01-stft.png")) else "<div class=noimg></div>"
        g = m.get("git") or {}
        sha = (g.get("sha") or "")[:8] + ("+" if g.get("dirty") else "")
        star = "<span class=star>&#9733;</span> " if m.get("starred") else ""
        cards.append(f'<a class=run href="{esc(n)}/index.html">{thumb}<b>{star}{esc(m["feature"])}</b>'
                     f'<div class=meta>{esc(m["created"][:16].replace("T", " "))} &middot; <code>{esc(sha)}</code></div>'
                     f'<div class=meta>{esc(" ".join(m["files"]) or "no files yet")}</div></a>')
    page = (f"<!doctype html><meta charset=utf-8><title>{esc(inst)} runs</title><style>{CSS}</style>{THEME_HEAD}{THEME_BUTTON}"
            f"<h1>{esc(inst)}</h1><p class=meta>{len(cards)} runs, newest first</p><div class=runs>{''.join(cards)}</div>")
    with open(os.path.join(d, "index.html"), "w") as fh:
        fh.write(page)


def refresh(run):
    run_page(run)
    inst_page(load(run)["inst"])
