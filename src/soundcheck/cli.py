"""soundcheck: A/B runs for instrument models.

Runs live in $SOUNDCHECK_ROOT (default ~/work/dsp/runs)/<inst>/<YYYYMMDD-HHMM>-<feature>/.
The top level of a run holds only reviewable files; intermediates go in work/.
Standard references live in <inst>/refs/ and can be named anywhere a file is accepted.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

ROLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RESERVED = {"listen", "work", "index", "notes", "summary", "latest", "refs"}
DEFAULT_ROLES = ["a", "b"]


def die(msg):
    print(f"soundcheck: {msg}", file=sys.stderr)
    raise SystemExit(2)


def root():
    return os.path.expanduser(os.environ.get("SOUNDCHECK_ROOT", "~/work/dsp/runs"))


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or die("empty name")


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


def refs_dir(inst):
    return os.path.join(inst_dir(inst), "refs")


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
    out = [os.path.join(d, n) for n in os.listdir(d) if n != "latest" and os.path.isfile(meta_path(os.path.join(d, n)))]
    return sorted(out, key=lambda r: load(r)["created"], reverse=True)


def select(inst, sel):
    if not sel:
        latest = os.path.join(inst_dir(inst), "latest")
        return os.path.realpath(latest) if os.path.exists(latest) else die(f"no runs for {inst}: start one with `soundcheck new <feature>`")
    if os.path.isdir(sel) and os.path.isfile(meta_path(sel)):
        return os.path.realpath(sel)
    rs = runs_of(inst)
    hits = (
        [r for r in rs if os.path.basename(r) == sel]
        or [r for r in rs if os.path.basename(r).startswith(sel)]
        or [r for r in rs if sel in load(r)["feature"]]
    )
    return hits[0] if hits else die(f"no run matching {sel!r} for {inst}")


def split_at(s):
    path, at, t0 = s.rpartition("@")
    if not at or not re.fullmatch(r"[0-9]*\.?[0-9]+", t0):
        return s, 0.0
    return path, float(t0)


def ref_paths(inst, name):
    """-> (decoded wav, original source) for a registered reference, or (None, None)."""
    d = refs_dir(inst)
    if not os.path.isdir(d):
        return None, None
    src = next((os.path.join(d, n) for n in sorted(os.listdir(d)) if n.startswith(name + ".src.")), None)
    return (os.path.join(d, name + ".wav"), os.path.realpath(src)) if src else (None, None)


def resolve(inst, s):
    """path[@t0] or refname[@t0] -> (file to decode, t0, refname, original source)."""
    name, t0 = split_at(s)
    path = os.path.realpath(os.path.expanduser(name))
    if os.path.isfile(path):
        return path, t0, None, path
    wav, orig = ref_paths(inst, name)
    if wav:
        return wav, t0, name, orig
    die(f"no such file or registered reference: {name}")


def ffmpeg_cut(src, out, t0=0.0, length=None):
    # ffmpeg for every format: it trims mp3 encoder delay (DSP.md rule 16) and seeks sample-accurately after -i
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src]
    if t0:
        cmd += ["-ss", f"{t0}"]
    if length:
        cmd += ["-t", f"{length}"]
    cmd += ["-c:a", "pcm_f32le", out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        die(f"ffmpeg failed on {src}:\n{r.stderr}")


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
    subprocess.run(cmd)


def dipstik():
    return os.path.expanduser(os.environ.get("SOUNDCHECK_DIPSTIK", "~/work/dsp/dipstik/dipstik.jl"))


def ordered_roles(meta):
    roles = list(meta["files"])
    first = [r for r in ("ref", "a", "b") if r in roles]
    return first + [r for r in roles if r not in first]


def log_command(run, name, cmd, r):
    logs = os.path.join(run, "work", "logs")
    os.makedirs(logs, exist_ok=True)
    with open(os.path.join(logs, f"{name}.log"), "a") as f:
        f.write(f"$ {' '.join(cmd)}\n{r.stdout}{r.stderr}\n")
    meta = load(run)
    meta["commands"].append({"name": name, "cmd": cmd, "exit": r.returncode, "at": dt.datetime.now().isoformat()})
    save(run, meta)


def cmd_plot(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    files = [os.path.join(run, f"{r}.wav") for r in ordered_roles(meta) if os.path.isfile(os.path.join(run, f"{r}.wav"))]
    if not files:
        die("no audio in the run: add files with `soundcheck add`")
    kinds = a.only or ",".join(["stft", "wave"] + (["diff", "ltas"] if len(files) > 1 else []) + (["env"] if a.f0 else []))
    cmd = ["julia", "--startup-file=no", dipstik(), "plot", kinds, f"--out-dir={run}", "--numbered", *files]
    for k in ("win", "fmax", "floor", "f0", "len", "zoom", "channel", "range", "nh"):
        v = getattr(a, k)
        if v is not None:
            cmd.append(f"--{k}={v}")
    if a.no_align:
        cmd.append("--no-align")
    if a.dry_run:
        return print(" ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    log_command(run, "plot", cmd, r)
    if r.returncode:
        die(f"dipstik plot failed (exit {r.returncode}):\n{r.stderr}")
    print(r.stdout, end="")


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

    s = sub.add_parser("path", parents=[common], help="print the run dir, or create and print work/<kind>")
    s.add_argument("kind", nargs="?")
    s.set_defaults(f=cmd_path)

    s = sub.add_parser("ls", parents=[common], help="list runs, newest first")
    s.add_argument("--all", action="store_true", help="every instrument")
    s.set_defaults(f=cmd_ls)

    a = p.parse_args(argv)
    a.f(a)
    return 0
