"""Run folders, metadata, references and shared helpers for soundcheck."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib

ROLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RESERVED = {"listen", "work", "index", "notes", "summary", "latest", "refs"}
DEFAULT_ROLES = ["a", "b"]


def die(msg):
    print(f"soundcheck: {msg}", file=sys.stderr)
    raise SystemExit(2)


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "soundcheck", "config.toml")


def config():
    path = config_path()
    if not os.path.exists(path):
        return {}
    with open(path, "rb") as f:
        try:
            return tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            die(f"bad config {path}: {e}")


def setting(key):
    """$SOUNDCHECK_<KEY>, else `key` from the config file, else None."""
    return os.environ.get(f"SOUNDCHECK_{key.upper()}") or config().get(key)


def root():
    return os.path.expanduser(setting("root") or "~/soundcheck-runs")


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or die("empty name")


def git(*args, cwd=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def instrument(flag):
    inst = flag or setting("inst")
    if not inst:
        top = git("rev-parse", "--show-toplevel")
        inst = top and os.path.basename(top)
    return slug(inst) if inst else die("no instrument: pass --inst, set SOUNDCHECK_INST or inst in the config file, or run inside the instrument's repo")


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
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode:
        die(f"ffmpeg failed on {src}:\n{r.stderr}")


def dipstik():
    path = setting("dipstik")
    found = os.path.expanduser(path) if path else shutil.which("dipstik.jl")
    return found or die(f"dipstik not found: set dipstik in {config_path()}, or SOUNDCHECK_DIPSTIK, or put dipstik.jl on PATH")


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


def discard(path):
    """To the macOS Trash with `trash` when it exists, else <root>/.trash/; never a hard delete."""
    t = shutil.which("trash")
    if t:
        subprocess.run([t, path], check=True)
        return
    bin_ = os.path.join(root(), ".trash")
    os.makedirs(bin_, exist_ok=True)
    shutil.move(path, os.path.join(bin_, f"{os.path.basename(path)}-{dt.datetime.now():%Y%m%d-%H%M%S%f}"))


def du(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs if not os.path.islink(os.path.join(d, f)))
