"""index.html for a run (players, plots, notes, summary) and for an instrument (all runs).

Local files only: relative links, no external resources, so a run folder can be copied or
zipped and still opens.
"""
import html
import json
import os
import re

from .runs import inst_dir, load, ordered_roles, runs_of

CSS = """
body{font:15px/1.45 -apple-system,system-ui,sans-serif;max-width:1500px;margin:24px auto;padding:0 20px;color:#1f2328;background:#fafafa}
h1{font-size:22px;margin:0 0 4px} h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #ddd;padding-bottom:4px}
.meta{color:#57606a;font-size:13px} .dirty{color:#bf3989}
.players{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:8px 18px}
.players div{display:flex;align-items:center;gap:10px} .players b{min-width:110px}
audio{width:100%;height:32px}
.plot{margin:14px 0} .plot img{max-width:100%;border:1px solid #ddd;background:#fff} .plot a{color:inherit}
table{border-collapse:collapse;font-size:13px;margin:8px 0} td,th{border:1px solid #d0d7de;padding:3px 8px;text-align:left}
th{background:#f0f2f4} code,pre{font:12px ui-monospace,Menlo,monospace;background:#f0f2f4;border-radius:3px}
pre{padding:8px;overflow:auto} details{margin:24px 0} summary{cursor:pointer;font-weight:600}
.runs{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.run{background:#fff;border:1px solid #ddd;border-radius:6px;padding:10px;text-decoration:none;color:inherit}
.run img{width:100%;height:150px;object-fit:cover;object-position:left top;background:#111;display:block;margin-bottom:6px}
.run .noimg{height:150px;background:#eee;margin-bottom:6px} .star{color:#bf8700}
"""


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


def run_page(run):
    meta = load(run)
    name = os.path.basename(run)
    roles = [r for r in ordered_roles(meta) if os.path.isfile(os.path.join(run, f"{r}.wav"))]
    players = (["listen"] if os.path.isfile(os.path.join(run, "listen.wav")) else []) + roles
    plots = sorted(n for n in os.listdir(run) if re.fullmatch(r"\d\d-[a-z0-9-]+\.png", n))
    parts = [f"<!doctype html><meta charset=utf-8><title>{esc(meta['inst'])}: {esc(meta['feature'])}</title><style>{CSS}</style>",
             f'<p class=meta><a href="../index.html">{esc(meta["inst"])}</a> / {esc(name)}</p>',
             f"<h1>{esc(meta['inst'])}: {esc(meta['feature'])}</h1>",
             f"<p class=meta>{esc(meta['created'][:16].replace('T', ' '))} &middot; {git_line(meta)}</p>"]
    notes = read(os.path.join(run, "notes.md"))
    if re.sub(r"(?m)^(#.*|Observed differences.*|\s*-\s*)$", "", notes).strip():   # skip the untouched template
        parts.append("<h2>Notes</h2>" + markdown(re.sub(r"\A#[^\n]*\n", "", notes)))
    if players:
        parts.append("<h2>Listen</h2><div class=players>" + "".join(
            f'<div><b>{esc(r)}</b><audio controls preload=none src="{esc(r)}.wav"></audio></div>' for r in players) + "</div>")
    if plots:
        parts.append("<h2>Plots</h2>" + "".join(
            f'<div class=plot><a href="{esc(p)}"><img loading=lazy src="{esc(p)}" alt="{esc(p)}"></a></div>' for p in plots))
    summary = read(os.path.join(run, "summary.md"))
    if summary.strip():
        parts.append("<h2>Summary</h2>" + markdown(re.sub(r"\A#[^\n]*\n", "", summary)))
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
    page = (f"<!doctype html><meta charset=utf-8><title>{esc(inst)} runs</title><style>{CSS}</style>"
            f"<h1>{esc(inst)}</h1><p class=meta>{len(cards)} runs, newest first</p><div class=runs>{''.join(cards)}</div>")
    with open(os.path.join(d, "index.html"), "w") as fh:
        fh.write(page)


def refresh(run):
    run_page(run)
    inst_page(load(run)["inst"])
