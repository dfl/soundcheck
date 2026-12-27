"""soundcheck: A/B runs for instrument models.

Runs live in $SOUNDCHECK_ROOT (default ~/work/dsp/runs)/<inst>/<YYYYMMDD-HHMM>-<feature>/.
The top level of a run holds only reviewable files; intermediates go in work/.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

ROLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RESERVED = {"listen", "work", "index", "notes", "summary", "latest"}
DEFAULT_ROLES = ["ref", "a", "b"]


def die(msg):
    print(f"soundcheck: {msg}", file=sys.stderr)
    raise SystemExit(2)


def root():
    return os.path.expanduser(os.environ.get("SOUNDCHECK_ROOT", "~/work/dsp/runs"))


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or die("empty feature name")


def git(*args, cwd=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def instrument(flag):
    inst = flag or os.environ.get("SOUNDCHECK_INST")
    if not inst:
        top = git("rev-parse", "--show-toplevel")
        inst = top and os.path.basename(top)
    return slug(inst) if inst else die("no instrument: pass --inst or set SOUNDCHECK_INST, or run inside the instrument's repo")


def git_info():
    top = git("rev-parse", "--show-toplevel")
    if not top:
        return None
    return {
        "repo": top,
        "sha": git("rev-parse", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(git("status", "--porcelain")),
    }


def inst_dir(inst):
    return os.path.join(root(), inst)


def meta_path(run):
    return os.path.join(run, "work", "run.json")


def load(run):
    with open(meta_path(run)) as f:
        return json.load(f)


def save(run, meta):
    tmp = meta_path(run) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(meta, f, indent=2)
    os.replace(tmp, meta_path(run))


def runs_of(inst):
    d = inst_dir(inst)
    if not os.path.isdir(d):
        return []
    out = [os.path.join(d, n) for n in os.listdir(d) if os.path.isfile(meta_path(os.path.join(d, n))) and n != "latest"]
    return sorted(out, key=lambda r: load(r)["created"], reverse=True)


def select(inst, sel):
    if not sel:
        latest = os.path.join(inst_dir(inst), "latest")
        return os.path.realpath(latest) if os.path.exists(latest) else die(f"no runs for {inst}: start one with `soundcheck new <feature>`")
    if os.path.isdir(sel) and os.path.isfile(meta_path(sel)):
        return os.path.realpath(sel)
    rs = runs_of(inst)
    hits = [r for r in rs if os.path.basename(r) == sel] or [r for r in rs if os.path.basename(r).startswith(sel)] or [r for r in rs if sel in load(r)["feature"]]
    if not hits:
        die(f"no run matching {sel!r} for {inst}")
    return hits[0]


def cmd_new(a):
    inst = instrument(a.inst)
    now = dt.datetime.now()
    base = f"{now:%Y%m%d-%H%M}-{slug(a.feature)}"
    d, n = os.path.join(inst_dir(inst), base), 2
    while os.path.exists(d):
        d, n = os.path.join(inst_dir(inst), f"{base}-{n}"), n + 1
    os.makedirs(os.path.join(d, "work"))
    with open(os.path.join(d, "notes.md"), "w") as f:
        f.write(f"# {inst}: {a.feature}\n\nObserved differences (time, Hz, dB):\n\n- \n")
    save(d, {
        "inst": inst,
        "feature": slug(a.feature),
        "created": now.isoformat(),
        "cwd": os.getcwd(),
        "git": git_info(),
        "starred": False,
        "files": {},
        "commands": [],
    })
    latest = os.path.join(inst_dir(inst), "latest")
    if os.path.lexists(latest):
        os.remove(latest)
    os.symlink(os.path.basename(d), latest)
    print(d)


def parse_src(s):
    path, at, t0 = s.rpartition("@") if "@" in s else (s, "", "")
    if at and not re.fullmatch(r"[0-9.]+", t0):
        path, t0 = s, ""
    path = os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(path):
        die(f"no such file: {path}")
    return path, float(t0) if t0 else 0.0


def cmd_add(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    src, t0 = parse_src(a.file)
    role = a.role or next((r for r in DEFAULT_ROLES[1:] if r not in meta["files"]), None) or die("a and b taken: pass --as <label>")
    if not ROLE.fullmatch(role) or role in RESERVED:
        die(f"bad role {role!r}: lowercase letters, digits and dashes, not one of {sorted(RESERVED)}")
    out = os.path.join(run, f"{role}.wav")
    if os.path.exists(out) and not a.force:
        die(f"{role}.wav exists in {os.path.basename(run)} (use --force)")
    # ffmpeg for every format: it trims mp3 encoder delay (DSP.md rule 16) and seeks sample-accurately after -i
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src]
    if t0:
        cmd += ["-ss", f"{t0}"]
    if a.len:
        cmd += ["-t", f"{a.len}"]
    cmd += ["-c:a", "pcm_f32le", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        die(f"ffmpeg failed on {src}:\n{r.stderr}")
    srcdir = os.path.join(run, "work", "src")
    os.makedirs(srcdir, exist_ok=True)
    link = os.path.join(srcdir, os.path.basename(src))
    if not os.path.lexists(link):
        os.symlink(src, link)
    meta["files"][role] = {"source": src, "t0": t0, "len": a.len, "added": dt.datetime.now().isoformat()}
    save(run, meta)
    print(out)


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


def main(argv=None):
    p = argparse.ArgumentParser(prog="soundcheck", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--inst", help="instrument (default: $SOUNDCHECK_INST or the git repo name)")
    common.add_argument("--run", help="run name, name prefix, or feature substring (default: latest)")

    s = sub.add_parser("new", parents=[common], help="start a run")
    s.add_argument("feature")
    s.set_defaults(f=cmd_new)

    s = sub.add_parser("add", parents=[common], help="copy or cut a file into the run")
    s.add_argument("file", help="path[@t0 seconds]")
    s.add_argument("--as", dest="role", help="ref, a, b, or a label like ablate-noise0 (default: next of a, b)")
    s.add_argument("--len", type=float, help="seconds to keep from t0")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_add)

    s = sub.add_parser("path", parents=[common], help="print the run dir, or create and print work/<kind>")
    s.add_argument("kind", nargs="?")
    s.set_defaults(f=cmd_path)

    s = sub.add_parser("ls", parents=[common], help="list runs, newest first")
    s.add_argument("--all", action="store_true", help="every instrument")
    s.set_defaults(f=cmd_ls)

    a = p.parse_args(argv)
    a.f(a)
    return 0
