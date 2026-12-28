"""soundcheck: diff for audio. A/B comparisons for DSP workflows.

Runs live in <root>/<inst>/<YYYYMMDD-HHMM>-<feature>/; root is `root` in
~/.config/soundcheck/config.toml or $SOUNDCHECK_ROOT (default ~/soundcheck-runs).
The top level of a run holds only reviewable files; intermediates go in work/.
Standard references live in <inst>/refs/ and can be named anywhere a file is accepted.
"""
import argparse
import datetime as dt
import os
import shutil
import subprocess

from . import index, tools
from .runs import (
    DEFAULT_ROLES,
    RESERVED,
    ROLE,
    die,
    dipstik,
    discard,
    du,
    ffmpeg_cut,
    git_info,
    inst_dir,
    instrument,
    load,
    log_command,
    ordered_roles,
    ref_paths,
    refs_dir,
    resolve,
    root,
    runs_of,
    save,
    select,
    slug,
    split_at,
)


def make_run(inst, feature, when, extra=None):
    base = f"{when:%Y%m%d-%H%M}-{slug(feature)}"
    d, n = os.path.join(inst_dir(inst), base), 2
    while os.path.exists(d):
        d, n = os.path.join(inst_dir(inst), f"{base}-{n}"), n + 1
    os.makedirs(os.path.join(d, "work"))
    with open(os.path.join(d, "notes.md"), "w") as f:
        f.write(f"# {inst}: {feature}\n\nObserved differences (time, Hz, dB):\n\n- \n")
    save(d, {
        "inst": inst,
        "feature": slug(feature),
        "created": when.isoformat(),
        "cwd": os.getcwd(),
        "git": git_info(),
        "starred": False,
        "files": {},
        "commands": [],
        **(extra or {}),
    })
    return d


def set_latest(inst, d):
    latest = os.path.join(inst_dir(inst), "latest")
    if os.path.lexists(latest):
        os.remove(latest)
    os.symlink(os.path.basename(d), latest)


def cmd_new(a):
    inst = instrument(a.inst)
    d = make_run(inst, a.feature, dt.datetime.now())
    set_latest(inst, d)
    print(d)


MEDIA = (".wav", ".flac", ".aif", ".aiff", ".mp3", ".png")


def cmd_import(a):
    """Move (or copy) an old folder into a run dated by its newest file; audio and images linked on top."""
    src = os.path.realpath(os.path.expanduser(a.dir))
    if not os.path.isdir(src):
        die(f"not a folder: {a.dir}")
    inst = instrument(a.inst)
    files = [os.path.join(d, f) for d, _, fs in os.walk(src) for f in fs]
    when = dt.datetime.fromtimestamp(max((os.path.getmtime(p) for p in files), default=os.path.getmtime(src)))
    feature = a.feature or os.path.basename(src)
    run = make_run(inst, feature, when, {"git": None, "imported": {"from": src, "at": dt.datetime.now().isoformat(), "copy": a.copy}})
    kept = os.path.join(run, "work", "imported", os.path.basename(src))
    os.makedirs(os.path.dirname(kept))
    (shutil.copytree if a.copy else shutil.move)(src, kept)
    meta = load(run)
    for d, _, fs in sorted(os.walk(kept)):
        for f in sorted(fs):
            stem, ext = os.path.splitext(f)
            if ext.lower() not in MEDIA:
                continue
            rel = os.path.relpath(os.path.join(d, stem), kept)
            name = slug(rel.replace(os.sep, "-"))
            while os.path.lexists(os.path.join(run, name + ext.lower())) or name in RESERVED:
                name += "-x"
            os.symlink(os.path.relpath(os.path.join(d, f), run), os.path.join(run, name + ext.lower()))
            if ext.lower() == ".wav":
                meta["files"][name] = {"source": os.path.join(d, f), "refname": None, "t0": 0.0, "len": None,
                                       "added": dt.datetime.now().isoformat()}
    save(run, meta)
    if not os.path.lexists(os.path.join(inst_dir(inst), "latest")):
        set_latest(inst, run)
    print(run)


def cmd_add(a):
    inst = instrument(a.inst)
    run = select(inst, a.run)
    meta = load(run)
    src, t0, refname, orig = resolve(inst, a.file)
    role = a.role or next((r for r in DEFAULT_ROLES if r not in meta["files"]), None) or die("a and b taken: pass --as <label>")
    if not ROLE.fullmatch(role) or role in RESERVED:
        die(f"bad role {role!r}: lowercase letters, digits and dashes, not one of {sorted(RESERVED)}")
    out = os.path.join(run, f"{role}.wav")
    if os.path.exists(out) and not a.force:
        die(f"{role}.wav exists in {os.path.basename(run)} (use --force)")
    ffmpeg_cut(src, out, t0, a.len)
    srcdir = os.path.join(run, "work", "src")
    os.makedirs(srcdir, exist_ok=True)
    link = os.path.join(srcdir, os.path.basename(orig))
    if not os.path.lexists(link):
        os.symlink(orig, link)
    meta["files"][role] = {"source": orig, "refname": refname, "t0": t0, "len": a.len, "added": dt.datetime.now().isoformat()}
    save(run, meta)
    print(out)


def cmd_ref(a):
    inst = instrument(a.inst)
    d = refs_dir(inst)
    if a.action == "ls":
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if ".src." in n:
                print(f"{n.split('.src.')[0]:20s} {os.path.realpath(os.path.join(d, n))}")
        return
    if not a.name or not a.file:
        die("usage: soundcheck ref add <name> <file>")
    name = slug(a.name)
    if ref_paths(inst, name)[0] and not a.force:
        die(f"reference {name!r} exists for {inst} (use --force)")
    src = os.path.realpath(os.path.expanduser(a.file))
    if not os.path.isfile(src):
        die(f"no such file: {src}")
    os.makedirs(d, exist_ok=True)
    for n in os.listdir(d):
        if n.startswith(name + ".src."):
            os.remove(os.path.join(d, n))
    os.symlink(src, os.path.join(d, f"{name}.src{os.path.splitext(src)[1] or '.audio'}"))
    ffmpeg_cut(src, os.path.join(d, f"{name}.wav"))
    print(os.path.join(d, f"{name}.wav"))


def cmd_play(a):
    inst = instrument(a.inst)
    name, t0 = split_at(a.what)
    target = None
    if ROLE.fullmatch(name):
        latest = os.path.join(inst_dir(inst), "latest")
        run = select(inst, a.run) if a.run or os.path.exists(latest) else None
        cand = run and os.path.join(run, f"{name}.wav")
        target = cand if cand and os.path.isfile(cand) else None
    target = target or resolve(inst, a.what)[0]
    cmd = ["ffplay", "-v", "error", "-nodisp", "-autoexit"]
    if t0:
        cmd += ["-ss", f"{t0:g}"]
    if a.len:
        cmd += ["-t", f"{a.len:g}"]
    cmd.append(target)
    if a.dry_run:
        return print(" ".join(cmd))
    subprocess.run(cmd, check=False)


def cmd_plot(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    files = [os.path.join(run, f"{r}.wav") for r in ordered_roles(meta) if os.path.isfile(os.path.join(run, f"{r}.wav"))]
    if not files:
        die("no audio in the run: add files with `soundcheck add`")
    several = len(files) > 1
    renders_only = several and "ref" not in meta["files"]   # same score, so a sample-by-sample residual means something
    kinds = a.only or ",".join(["stft", "wave"] + (["diff", "ltas"] if several else []) + (["env"] if a.f0 else [])
                               + (["residual"] if renders_only else []) + (["changes"] if several else []))
    jl = ["julia", "--startup-file=no", dipstik()]
    cmd = [*jl, "plot", kinds, f"--out-dir={run}", "--numbered", f"--axes-dir={os.path.join(run, 'work', 'axes')}", *files]
    for k in ("win", "fmax", "floor", "f0", "len", "zoom", "channel", "range", "nh"):
        v = getattr(a, k)
        if v is not None:
            cmd.append(f"--{k}={v}")
    if a.no_align:
        cmd.append("--no-align")
    # layers: the registered images and residue audio behind the run page's Compare panel
    layers = None
    if several and not a.only:
        layers = [*jl, "layers", f"--out-dir={os.path.join(run, 'work', 'layers')}", *files]
        layers += [f"--{k}={getattr(a, k)}" for k in ("win", "floor", "channel", "len") if getattr(a, k) is not None]
    if a.dry_run:
        print(" ".join(cmd))
        return layers and print(" ".join(layers))
    procs = [(name, c, subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
             for name, c in (("plot", cmd), ("layers", layers)) if c]
    failed = []
    for name, c, p in procs:
        out, err = p.communicate()
        log_command(run, name, c, subprocess.CompletedProcess(c, p.returncode, out, err))
        if p.returncode:
            failed.append(f"dipstik {name} failed (exit {p.returncode}):\n{err}")
        elif name == "plot":
            print(out, end="")
    if failed:
        die("\n".join(failed))


REFRESH = {"new", "import", "star", "add", "plot", "dip", "listen", "exec", "render"}


def cmd_index(a):
    inst = instrument(a.inst)
    targets = runs_of(inst) if a.all else [select(inst, a.run)]
    for r in targets:
        index.run_page(r)
    index.inst_page(inst)
    print(os.path.join(inst_dir(inst), "index.html") if a.all else os.path.join(targets[0], "index.html"))


def cmd_open(a):
    inst = instrument(a.inst)
    page = os.path.join(inst_dir(inst), "index.html") if a.inst_page else os.path.join(select(inst, a.run), "index.html")
    if not os.path.isfile(page):
        index.inst_page(inst) if a.inst_page else index.run_page(os.path.dirname(page))
    if a.dry_run:
        return print(page)
    subprocess.run(["open", page], check=False)


def cmd_path(a):
    run = select(instrument(a.inst), a.run)
    if not a.kind:
        return print(run)
    parts = a.kind.strip("/").split("/")
    if parts[0] != "work" or any(p in ("", ".", "..") for p in parts):
        die("only work/<kind> paths can be requested; the top level is for reviewable files")
    p = os.path.join(run, *parts)
    os.makedirs(p, exist_ok=True)
    print(p)


def cmd_ls(a):
    insts = [instrument(a.inst)] if not a.all else sorted(n for n in os.listdir(root()) if not n.startswith("."))
    for inst in insts:
        for r in runs_of(inst):
            m = load(r)
            g = m.get("git") or {}
            star = "*" if m.get("starred") else " "
            sha = (g.get("sha") or "")[:8] + ("+" if g.get("dirty") else "")
            name = os.path.basename(r) if not a.all else f"{inst}/{os.path.basename(r)}"
            print(f"{name:48s} {star} {sha:10s} {' '.join(m['files'])}")


def cmd_star(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    meta["starred"] = not a.off
    save(run, meta)
    print(("unstarred " if a.off else "starred ") + os.path.basename(run))


REBUILT = ("dip", "renders")   # remade by dip, or copies of the files on top (play/layers/axes feed the page: kept)
RAW = (".f32", ".f64", ".raw", ".pcm")


def rebuildable(work):
    """What `gc --work-only` may drop: rebuilt folders, and raw sample dumps anywhere in work/."""
    out = [os.path.join(work, n) for n in REBUILT if os.path.isdir(os.path.join(work, n))]
    for d, dirs, fs in os.walk(work):
        dirs[:] = [x for x in dirs if os.path.join(d, x) not in out]
        out += [os.path.join(d, f) for f in fs if f.lower().endswith(RAW)]
    return out


def cmd_gc(a):
    """Old unstarred runs (and _scratch items older than 3 days) to the Trash. Dry run unless --yes."""
    now = dt.datetime.now()
    insts = [slug(a.inst)] if a.inst else sorted(n for n in os.listdir(root()) if not n.startswith((".", "_"))
                                                and os.path.isdir(os.path.join(root(), n)))
    victims = []
    for inst in insts:
        latest = os.path.realpath(os.path.join(inst_dir(inst), "latest"))
        for r in runs_of(inst):
            m = load(r)
            if m.get("starred") or os.path.realpath(r) == latest:
                continue
            if (now - dt.datetime.fromisoformat(m["created"])).days < a.days:
                continue
            if a.work_only:
                victims += rebuildable(os.path.join(r, "work"))
            else:
                victims.append(r)
    scratch = os.path.join(root(), "_scratch")
    if not a.work_only and os.path.isdir(scratch):
        victims += [os.path.join(scratch, n) for n in sorted(os.listdir(scratch))
                    if (now.timestamp() - os.path.getmtime(os.path.join(scratch, n))) > 3 * 86400]
    total = 0
    for v in victims:
        size = du(v)
        total += size
        print(f"{size / 1e6:9.1f} MB  {os.path.relpath(v, root())}")
    if not victims:
        print("nothing to collect")
        return
    if not a.yes:
        print(f"dry run: {len(victims)} items, {total / 1e6:.0f} MB. Add --yes to move them to the Trash.")
        return
    for v in victims:
        discard(v)
    for r in sorted({os.path.dirname(os.path.dirname(v)) for v in victims if f"{os.sep}work{os.sep}" in v}):
        if os.path.isfile(os.path.join(r, "work", "run.json")):
            index.run_page(r)
    for inst in insts:
        index.inst_page(inst)
    print(f"moved {len(victims)} items, {total / 1e6:.0f} MB, to the Trash")


def main(argv=None):
    p = argparse.ArgumentParser(prog="soundcheck", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--inst", help="instrument (default: $SOUNDCHECK_INST, inst in the config file, or the git repo name)")
    common.add_argument("--run", help="run name, name prefix, or feature substring (default: latest)")

    s = sub.add_parser("new", parents=[common], help="start a run")
    s.add_argument("feature")
    s.set_defaults(f=cmd_new)

    s = sub.add_parser("import", parents=[common], help="move an old folder into a run dated by its newest file")
    s.add_argument("dir")
    s.add_argument("--feature", help="default: the folder name")
    s.add_argument("--copy", action="store_true", help="copy instead of move")
    s.set_defaults(f=cmd_import)

    s = sub.add_parser("add", parents=[common], help="copy or cut a file or reference into the run")
    s.add_argument("file", help="path[@t0] or registered reference[@t0]")
    s.add_argument("--as", dest="role", help="ref, a, b, or a label like ablate-noise0 (default: next of a, b)")
    s.add_argument("--len", type=float, help="seconds to keep from t0")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_add)

    s = sub.add_parser("ref", parents=[common], help="standard references: ref add <name> <file>, ref ls")
    s.add_argument("action", choices=["add", "ls"])
    s.add_argument("name", nargs="?")
    s.add_argument("file", nargs="?")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_ref)

    s = sub.add_parser("play", parents=[common], help="play a role, reference or file, or a section: play master@12.3 --len 1.5")
    s.add_argument("what", help="role (ref, a, b, listen, ...), registered reference, or path, with optional @t0")
    s.add_argument("--len", type=float, help="seconds to play")
    s.add_argument("--dry-run", action="store_true", help="print the ffplay command")
    s.set_defaults(f=cmd_play)

    s = sub.add_parser("plot", parents=[common], help="comparison plots of the run's files (dipstik plot), numbered PNGs at the top level")
    s.add_argument("--only", help="kinds, comma-separated: stft, wave, diff, ltas, env (default: stft,wave; plus diff,ltas with 2+ files; plus env with --f0)")
    s.add_argument("--win", help="STFT window ms (5-10 attacks, 20-30 fast notes, 60+ single partials)")
    s.add_argument("--fmax", help="top of the linear STFT panel, Hz")
    s.add_argument("--floor", help="dB range below each file's loudest bin")
    s.add_argument("--f0", help="label the STFT axis in harmonics: HZ or HZ,HZ,... per file")
    s.add_argument("--len", help="seconds from the start of each file")
    s.add_argument("--zoom", help="wave: zoomed column LEN@T")
    s.add_argument("--channel", help="left|right|mid|side for stereo files")
    s.add_argument("--range", help="diff: colour range +-dB")
    s.add_argument("--nh", help="env: number of harmonics")
    s.add_argument("--no-align", action="store_true", help="diff: skip cross-correlation alignment")
    s.add_argument("--dry-run", action="store_true", help="print the dipstik command")
    s.set_defaults(f=cmd_plot)

    s = sub.add_parser("dip", parents=[common], help="dipstik on every file (6 at a time); summary.md table, raw JSON in work/dip/")
    s.add_argument("--dry-run", action="store_true", help="print the dipstik commands")
    s.add_argument("args", nargs=argparse.REMAINDER, help="after --: extra dipstik flags, e.g. -- --freqs=220,440 --partials")
    s.set_defaults(f=tools.cmd_dip)

    s = sub.add_parser("listen", parents=[common], help="listen.wav: the files in order, loudness-matched, with gaps")
    s.add_argument("--gap", type=float, default=0.5, help="seconds of silence between files (default 0.5)")
    s.add_argument("--only", help="roles to include, comma-separated (default: all, ref first)")
    s.add_argument("--no-match", action="store_true", help="keep levels as they are (still trimmed to -1 dBFS peak)")
    s.set_defaults(f=tools.cmd_listen)

    s = sub.add_parser("exec", parents=[common], help="run a command on the run's files: exec -- cmd {ref} {a} {b} {work} {run}")
    s.add_argument("args", nargs=argparse.REMAINDER)
    s.set_defaults(f=tools.cmd_exec)

    s = sub.add_parser("render", parents=[common], help="run a renderer that writes {out}, file the result as a role")
    s.add_argument("--as", dest="role", required=True, help="role for the result: a, b, or a label like ablate-noise0")
    s.add_argument("--force", action="store_true")
    s.add_argument("args", nargs=argparse.REMAINDER, help="after --: the renderer command, with {out}")
    s.set_defaults(f=tools.cmd_render)

    s = sub.add_parser("index", parents=[common], help="rebuild index.html for the run (and the instrument page)")
    s.add_argument("--all", action="store_true", help="every run of the instrument")
    s.set_defaults(f=cmd_index)

    s = sub.add_parser("open", parents=[common], help="open the run's index.html in the browser")
    s.add_argument("--inst-page", action="store_true", help="open the instrument's list of runs instead")
    s.add_argument("--dry-run", action="store_true", help="print the path")
    s.set_defaults(f=cmd_open)

    s = sub.add_parser("path", parents=[common], help="print the run dir, or create and print work/<kind>")
    s.add_argument("kind", nargs="?")
    s.set_defaults(f=cmd_path)

    s = sub.add_parser("star", parents=[common], help="keep a run forever (gc skips it); --off to undo")
    s.add_argument("--off", action="store_true")
    s.set_defaults(f=cmd_star)

    s = sub.add_parser("gc", parents=[common], help="old unstarred runs to the Trash (dry run unless --yes)")
    s.add_argument("--days", type=int, default=30, help="older than this many days (default 30)")
    s.add_argument("--work-only", action="store_true",
                   help="only what can be rebuilt: dip, renders and raw .f32/.f64 dumps in work/")
    s.add_argument("--yes", action="store_true", help="really move them to the Trash")
    s.set_defaults(f=cmd_gc)

    s = sub.add_parser("ls", parents=[common], help="list runs, newest first")
    s.add_argument("--all", action="store_true", help="every instrument")
    s.set_defaults(f=cmd_ls)

    a = p.parse_args(argv)
    a.f(a)
    if a.cmd in REFRESH and not getattr(a, "dry_run", False):
        index.refresh(select(instrument(a.inst), a.run))
    return 0
