"""Commands that run tools on a run's files: dip, listen, exec, render."""
import datetime as dt
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .runs import (
    die,
    dipstik,
    ffmpeg_cut,
    instrument,
    load,
    log_command,
    ordered_roles,
    save,
    select,
)

DIP_WORKERS = 6  # Julia starts slowly; about 6 at once keeps the machine responsive


def role_files(run, meta):
    return [(r, os.path.join(run, f"{r}.wav")) for r in ordered_roles(meta) if os.path.isfile(os.path.join(run, f"{r}.wav"))]


def passthrough(args):
    return args[1:] if args and args[0] == "--" else args


# --- dip ---

def dip_commands(run, meta, extra):
    files = role_files(run, meta)
    base = files[0][1] if files else None   # ref when there is one (ordered first), else the first render
    cmds = []
    for role, path in files:
        cmd = ["julia", "--startup-file=no", dipstik(), path, "--json", *extra]
        if path != base:
            cmd.append(f"--reference={base}")
        cmds.append((role, cmd))
    return cmds


def fmt(v, spec="{:.1f}"):
    return "-" if v is None else spec.format(v)


def summary_table(results):
    base = results[0][0] if results else "ref"
    rows = [f"| file | status | peak dBFS | RMS dBFS | DC | clipped | pitch Hz | centroid Hz | cepstral dist. to {base} | problems / failures |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for role, j, err in results:
        if j is None:
            rows.append(f"| {role} | ERROR | | | | | | | | {err.strip().splitlines()[-1] if err.strip() else 'no output'} |")
            continue
        td, fd = j.get("time_domain", {}), j.get("frequency_domain", {})
        ref = j.get("reference") or {}
        clipped = sum(c["n_clipped"] for c in j["channels"]) if j.get("channels") else td.get("n_clipped")
        notes = [p["message"] for p in j.get("problems", [])] + [f["message"] for f in j.get("assertion_failures", [])]
        rows.append("| " + " | ".join([
            role, j["status"], fmt(td.get("peak_db")), fmt(td.get("rms_db")), fmt(td.get("dc_offset"), "{:.4f}"),
            str(clipped), fmt(fd.get("pitch_hz")), fmt(fd.get("spectral_centroid"), "{:.0f}"),
            fmt(ref.get("cepstral_distance"), "{:.4f}"), "; ".join(notes) or "",
        ]) + " |")
    return "\n".join(rows) + "\n"


def cmd_dip(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    cmds = dip_commands(run, meta, passthrough(a.args))
    if not cmds:
        die("no audio in the run: add files with `soundcheck add`")
    if a.dry_run:
        for _, cmd in cmds:
            print(" ".join(cmd))
        return
    out = os.path.join(run, "work", "dip")
    os.makedirs(out, exist_ok=True)

    def one(item):
        role, cmd = item
        return role, cmd, subprocess.run(cmd, capture_output=True, text=True, check=False)

    with ThreadPoolExecutor(DIP_WORKERS) as ex:
        done = list(ex.map(one, cmds))
    results = []
    for role, cmd, r in done:
        log_command(run, "dip", cmd, r)
        try:
            j = json.loads(r.stdout)
        except json.JSONDecodeError:
            j = None
        if j is not None:
            with open(os.path.join(out, f"{role}.json"), "w") as f:
                f.write(r.stdout)
        results.append((role, j, r.stderr))
    table = summary_table(results)
    with open(os.path.join(run, "summary.md"), "w") as f:
        f.write(f"# dipstik, {dt.datetime.now():%Y-%m-%d %H:%M}\n\n{table}\nRaw JSON: work/dip/<file>.json\n")
    print(table, end="")


# --- listen ---

def measure(path):
    """-> (loudness in LUFS, or RMS dBFS for clips too short to gate; peak dBFS; method)."""
    r = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "ebur128=framelog=quiet,astats=metadata=0", "-f", "null", "-"],
                       capture_output=True, text=True, check=False)
    if r.returncode:
        die(f"ffmpeg could not measure {path}:\n{r.stderr}")
    lufs = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r.stderr)
    rms = re.findall(r"RMS level dB:\s+(-?[\d.]+|-inf)", r.stderr)
    peak = re.findall(r"Peak level dB:\s+(-?[\d.]+|-inf)", r.stderr)
    num = lambda v: float("-inf") if v == "-inf" else float(v)
    pk = num(peak[-1]) if peak else 0.0
    if lufs and num(lufs[-1]) > -69.0:
        return num(lufs[-1]), pk, "LUFS"
    return (num(rms[-1]) if rms else -120.0), pk, "RMS"


def cmd_listen(a):
    run = select(instrument(a.inst), a.run)
    meta = load(run)
    files = [(r, p) for r, p in role_files(run, meta) if not a.only or r in a.only.split(",")]
    if not files:
        die("no audio in the run: add files with `soundcheck add`")
    m = {r: measure(p) for r, p in files}
    methods = {v[2] for v in m.values()}
    if len(methods) > 1:  # compare like with like
        m = {r: (measure_rms(p), m[r][1], "RMS") for r, p in files}
    target = m[files[0][0]][0]
    gains = {r: (0.0 if a.no_match else target - m[r][0]) for r, _ in files}
    head = max(m[r][1] + gains[r] for r, _ in files)
    trim = min(0.0, -1.0 - head)  # nothing above -1 dBFS
    gains = {r: g + trim for r, g in gains.items()}
    sr = sample_rate(files[0][1])
    inputs, chains = [], []
    for i, (r, p) in enumerate(files):
        inputs += ["-i", p]
        pad = f",apad=pad_dur={a.gap}" if i < len(files) - 1 else ""
        chains.append(f"[{i}:a]aresample={sr},aformat=sample_fmts=fltp:channel_layouts=stereo,volume={gains[r]:.3f}dB{pad}[s{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[s{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=0:a=1[out]"
    out = os.path.join(run, "listen.wav")
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]", "-c:a", "pcm_f32le", out]
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    log_command(run, "listen", cmd, r)
    if r.returncode:
        die(f"ffmpeg failed building listen.wav:\n{r.stderr}")
    meta = load(run)
    meta["listen"] = {"order": [r for r, _ in files], "gain_db": {k: round(v, 2) for k, v in gains.items()},
                      "level": {r: round(m[r][0], 2) for r, _ in files}, "method": m[files[0][0]][2], "gap": a.gap}
    save(run, meta)
    for rr, _ in files:
        print(f"{rr:16s} {m[rr][2]} {m[rr][0]:7.1f}  gain {gains[rr]:+6.1f} dB")
    print(out)


def measure_rms(path):
    r = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "astats=metadata=0", "-f", "null", "-"],
                       capture_output=True, text=True, check=False)
    rms = re.findall(r"RMS level dB:\s+(-?[\d.]+)", r.stderr)
    return float(rms[-1]) if rms else -120.0


def sample_rate(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                        "-of", "csv=p=0", path], capture_output=True, text=True, check=False)
    return int(r.stdout.strip() or 48000)


# --- exec and render ---

def placeholders(run, meta, extra=None):
    m = {"run": run, "work": os.path.join(run, "work")}
    m.update({r: p for r, p in role_files(run, meta)})
    m.update(extra or {})
    return m


def fill(args, mapping):
    """Replace {name} for known names only, so shell braces and unknown words pass through."""
    pat = re.compile(r"\{([a-z0-9][a-z0-9-]*)\}")
    return [pat.sub(lambda mm: mapping.get(mm.group(1), mm.group(0)), x) for x in args]


def run_logged(run, name, cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    log_command(run, name, cmd, r)
    print(r.stdout, end="")
    if r.returncode:
        die(f"{name} failed (exit {r.returncode}):\n{r.stderr}")
    return r


def cmd_exec(a):
    run = select(instrument(a.inst), a.run)
    args = passthrough(a.args)
    if not args:
        die("usage: soundcheck exec -- <command with {ref} {a} {b} {work} {run}>")
    run_logged(run, "exec", fill(args, placeholders(run, load(run))))


def cmd_render(a):
    from .runs import RESERVED, ROLE
    run = select(instrument(a.inst), a.run)
    role = a.role
    if not ROLE.fullmatch(role) or role in RESERVED:
        die(f"bad role {role!r}")
    args = passthrough(a.args)
    if not any("{out}" in x or "{outdir}" in x for x in args):
        die("the command must write to {out} (a file) or into {outdir} as <role>.wav")
    top = os.path.join(run, f"{role}.wav")
    if os.path.exists(top) and not a.force:
        die(f"{role}.wav exists (use --force)")
    rdir = os.path.join(run, "work", "renders")
    os.makedirs(rdir, exist_ok=True)
    out = os.path.join(rdir, f"{role}.wav")
    cmd = fill(args, placeholders(run, load(run), {"out": out, "outdir": rdir}))
    run_logged(run, "render", cmd)
    if not os.path.isfile(out):
        die(f"the command exited 0 but did not write {out}")
    with open(out, "rb") as f:
        head = f.read(12)
    if head[:4] not in (b"RIFF", b"RF64", b"BW64") or head[8:12] != b"WAVE":
        die(f"{out} is not a WAV file (raw samples?): write a WAV header so the sample rate and channels are recorded")
    ffmpeg_cut(out, top)
    meta = load(run)
    meta["files"][role] = {"source": out, "refname": None, "t0": 0.0, "len": None, "render": cmd,
                           "added": dt.datetime.now().isoformat()}
    save(run, meta)
    print(top)
