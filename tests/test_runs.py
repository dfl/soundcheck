import json
import os
import subprocess

import numpy as np
import pytest
import soundfile as sf

from soundcheck import cli

SR = 48000


@pytest.fixture
def root(tmp_path, monkeypatch):
    r = tmp_path / "runs"
    monkeypatch.setenv("SOUNDCHECK_ROOT", str(r))
    monkeypatch.delenv("SOUNDCHECK_INST", raising=False)
    return r


@pytest.fixture
def repo(tmp_path, monkeypatch):
    d = tmp_path / "erhu"
    d.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    (d / "x.txt").write_text("x")
    subprocess.run(["git", "add", "."], cwd=d, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], cwd=d, check=True)
    monkeypatch.chdir(d)
    return d


def sine(path, f=440.0, dur=2.0, sr=SR):
    t = np.arange(int(dur * sr)) / sr
    x = 0.5 * np.sin(2 * np.pi * f * t)
    x[int(1.0 * sr)] = 0.9  # marker sample at exactly 1.0 s
    sf.write(path, x.astype(np.float32), sr, subtype="FLOAT")
    return path


def run(*args):
    return cli.main(list(args))


def test_new_makes_named_run_with_work_dir_and_latest(root, repo, capsys):
    run("new", "bow-pressure")
    out = capsys.readouterr().out.strip()
    d = root / "erhu"
    runs = [p for p in d.iterdir() if p.name not in ("latest", "index.html")]
    assert len(runs) == 1
    name = runs[0].name
    assert name.endswith("-bow-pressure")
    assert len(name.split("-")[0]) == 8 and len(name.split("-")[1]) == 4
    assert out == str(runs[0])
    assert (d / "latest").resolve() == runs[0].resolve()
    meta = json.loads((runs[0] / "work" / "run.json").read_text())
    assert meta["inst"] == "erhu"
    assert meta["feature"] == "bow-pressure"
    assert len(meta["git"]["sha"]) == 40
    assert meta["git"]["dirty"] is False
    assert (runs[0] / "notes.md").exists()


def test_new_records_dirty_tree(root, repo, capsys):
    (repo / "x.txt").write_text("changed")
    run("new", "dirty-one")
    d = next(p for p in (root / "erhu").iterdir() if p.name.endswith("dirty-one"))
    assert json.loads((d / "work" / "run.json").read_text())["git"]["dirty"] is True


def test_feature_is_slugged(root, repo, capsys):
    run("new", "Bow Pressure v2!")
    assert any(p.name.endswith("-bow-pressure-v2") for p in (root / "erhu").iterdir())


def test_inst_flag_and_env_override_repo_name(root, repo, monkeypatch, capsys):
    run("new", "x", "--inst", "fujara")
    assert (root / "fujara" / "latest").exists()
    monkeypatch.setenv("SOUNDCHECK_INST", "tanpura")
    run("new", "y")
    assert (root / "tanpura" / "latest").exists()


def test_no_inst_outside_repo_is_an_error(root, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        run("new", "x")


def test_add_cuts_at_t0_and_records_source(root, repo, tmp_path, capsys):
    src = sine(tmp_path / "rec.wav")
    run("new", "cut")
    run("add", f"{src}@0.5", "--as", "ref", "--len", "1.0")
    d = (root / "erhu" / "latest").resolve()
    x, sr = sf.read(d / "ref.wav")
    assert sr == SR
    assert len(x) == SR
    assert np.argmax(np.abs(x)) == SR // 2  # marker at 1.0 s lands at 0.5 s
    meta = json.loads((d / "work" / "run.json").read_text())
    f = meta["files"]["ref"]
    assert f["t0"] == 0.5 and f["len"] == 1.0
    assert f["source"] == str(src)
    assert os.path.islink(d / "work" / "src" / "rec.wav")


def test_add_whole_file_defaults_role_from_order(root, repo, tmp_path, capsys):
    a = sine(tmp_path / "base.wav", 220)
    b = sine(tmp_path / "cand.wav", 330)
    run("new", "order")
    run("add", str(a))
    run("add", str(b))
    d = (root / "erhu" / "latest").resolve()
    assert (d / "a.wav").exists() and (d / "b.wav").exists()
    assert len(sf.read(d / "a.wav")[0]) == 2 * SR


def test_add_custom_label_and_rejects_bad_names(root, repo, tmp_path, capsys):
    a = sine(tmp_path / "n.wav")
    run("new", "labels")
    run("add", str(a), "--as", "ablate-noise0")
    assert ((root / "erhu" / "latest") / "ablate-noise0.wav").exists()
    for bad in ["listen", "Bad Name", "../x", "work"]:
        with pytest.raises(SystemExit):
            run("add", str(a), "--as", bad)


def test_add_refuses_to_overwrite_without_force(root, repo, tmp_path, capsys):
    a = sine(tmp_path / "n.wav")
    run("new", "ow")
    run("add", str(a), "--as", "a")
    with pytest.raises(SystemExit):
        run("add", str(a), "--as", "a")
    run("add", str(a), "--as", "a", "--force")


def test_path_prints_run_and_work_kinds(root, repo, capsys):
    run("new", "paths")
    capsys.readouterr()
    run("path")
    d = capsys.readouterr().out.strip()
    run("path", "work/analysis")
    w = capsys.readouterr().out.strip()
    assert w == os.path.join(d, "work", "analysis")
    assert os.path.isdir(w)
    with pytest.raises(SystemExit):
        run("path", "plots")  # only work/<kind> may be requested


def test_run_selector_by_feature(root, repo, capsys):
    run("new", "first")
    run("new", "second")
    capsys.readouterr()
    run("path", "--run", "first")
    assert capsys.readouterr().out.strip().endswith("-first")


def test_ls_lists_runs_newest_first_with_roles(root, repo, tmp_path, capsys):
    a = sine(tmp_path / "n.wav")
    run("new", "one")
    run("new", "two")
    run("add", str(a), "--as", "ref")
    capsys.readouterr()
    run("ls")
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].split()[0].endswith("-two") and "ref" in lines[0]
    assert lines[1].split()[0].endswith("-one")


def test_ref_add_links_original_and_decodes_once(root, repo, tmp_path, capsys):
    src = sine(tmp_path / "master take.wav")
    run("ref", "add", "master", str(src))
    d = root / "erhu" / "refs"
    assert os.path.islink(d / "master.src.wav")
    assert os.path.realpath(d / "master.src.wav") == str(src)
    x, sr = sf.read(d / "master.wav")
    assert sr == SR and len(x) == 2 * SR
    capsys.readouterr()
    run("ref", "ls")
    assert "master" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        run("ref", "add", "master", str(src))


def test_add_accepts_registered_ref_name(root, repo, tmp_path, capsys):
    src = sine(tmp_path / "m.wav")
    run("ref", "add", "master", str(src))
    run("new", "with-master")
    run("add", "master@0.5", "--as", "ref", "--len", "1.0")
    d = (root / "erhu" / "latest").resolve()
    x, _ = sf.read(d / "ref.wav")
    assert np.argmax(np.abs(x)) == SR // 2
    f = json.loads((d / "work" / "run.json").read_text())["files"]["ref"]
    assert f["refname"] == "master" and f["source"] == str(src)


def test_play_dry_run_builds_ffplay_section(root, repo, tmp_path, capsys):
    src = sine(tmp_path / "m.wav")
    run("ref", "add", "master", str(src))
    run("new", "p")
    run("add", str(src), "--as", "b")
    capsys.readouterr()
    run("play", "master@12.3", "--len", "1.5", "--dry-run")
    cmd = capsys.readouterr().out.split()
    assert cmd[0] == "ffplay" and "-nodisp" in cmd and "-autoexit" in cmd
    assert cmd[cmd.index("-ss") + 1] == "12.3" and cmd[cmd.index("-t") + 1] == "1.5"
    assert cmd[-1] == str(root / "erhu" / "refs" / "master.wav")
    run("play", "b", "--dry-run")
    cmd = capsys.readouterr().out.split()
    assert "-ss" not in cmd and cmd[-1].endswith("/b.wav")
    with pytest.raises(SystemExit):
        run("play", "nothing-here", "--dry-run")


def test_root_defaults_to_home_soundcheck_runs(monkeypatch):
    from soundcheck import runs
    monkeypatch.delenv("SOUNDCHECK_ROOT", raising=False)
    assert runs.root() == os.path.expanduser("~/soundcheck-runs")


def test_dipstik_env_then_path_then_error(monkeypatch, tmp_path):
    from soundcheck import runs
    monkeypatch.setenv("SOUNDCHECK_DIPSTIK", "/x/dipstik.jl")
    assert runs.dipstik() == "/x/dipstik.jl"
    monkeypatch.delenv("SOUNDCHECK_DIPSTIK")
    jl = tmp_path / "dipstik.jl"
    jl.write_text("")
    jl.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert runs.dipstik() == str(jl)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit):
        runs.dipstik()


def write_config(tmp_path, text):
    d = tmp_path / "xdg" / "soundcheck"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.toml").write_text(text)


def test_config_file_sets_root_dipstik_inst(monkeypatch, tmp_path):
    from soundcheck import runs
    for k in ("SOUNDCHECK_ROOT", "SOUNDCHECK_DIPSTIK", "SOUNDCHECK_INST"):
        monkeypatch.delenv(k, raising=False)
    write_config(tmp_path, 'root = "~/my-runs"\ndipstik = "~/d/dipstik.jl"\ninst = "Sitar"\n')
    assert runs.root() == os.path.expanduser("~/my-runs")
    assert runs.dipstik() == os.path.expanduser("~/d/dipstik.jl")
    assert runs.instrument(None) == "sitar"


def test_env_overrides_config_file(monkeypatch, tmp_path):
    from soundcheck import runs
    write_config(tmp_path, 'root = "/from/config"\ndipstik = "/from/config.jl"\ninst = "sitar"\n')
    monkeypatch.setenv("SOUNDCHECK_ROOT", "/from/env")
    monkeypatch.setenv("SOUNDCHECK_DIPSTIK", "/from/env.jl")
    monkeypatch.setenv("SOUNDCHECK_INST", "erhu")
    assert runs.root() == "/from/env"
    assert runs.dipstik() == "/from/env.jl"
    assert runs.instrument(None) == "erhu"
    assert runs.instrument("tanpura") == "tanpura"


def test_config_defaults_to_dot_config(monkeypatch, tmp_path):
    from soundcheck import runs
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert runs.config_path() == str(tmp_path / ".config" / "soundcheck" / "config.toml")


def test_bad_config_file_dies(monkeypatch, tmp_path):
    from soundcheck import runs
    monkeypatch.delenv("SOUNDCHECK_ROOT", raising=False)
    write_config(tmp_path, "root = \n")
    with pytest.raises(SystemExit):
        runs.root()


def old_dir(tmp_path, when=1_700_000_000):
    d = tmp_path / "mode-renders"
    (d / "sub").mkdir(parents=True)
    sine(str(d / "Tweed Clean.wav"))
    sine(str(d / "sub" / "x.wav"), f=220)
    (d / "plot.png").write_bytes(b"\x89PNG")
    (d / "notes.txt").write_text("n")
    for p in d.rglob("*"):
        os.utime(p, (when, when))
    return d


def test_import_moves_dir_into_dated_run(root, tmp_path, capsys):
    src = old_dir(tmp_path)
    run("import", str(src), "--inst", "triode-pod")
    out = capsys.readouterr().out.strip()
    import datetime as dt
    stamp = dt.datetime.fromtimestamp(1_700_000_000).strftime("%Y%m%d-%H%M")
    assert os.path.basename(out) == f"{stamp}-mode-renders"
    assert not src.exists()
    kept = os.path.join(out, "work", "imported", "mode-renders")
    assert os.path.isfile(os.path.join(kept, "notes.txt"))
    # audio and images on top, linked to the kept originals
    for name in ("tweed-clean.wav", "sub-x.wav", "plot.png"):
        p = os.path.join(out, name)
        assert os.path.islink(p) and os.path.exists(p)
    with open(os.path.join(out, "work", "run.json")) as f:
        meta = json.load(f)
    assert meta["imported"]["from"] == str(src)
    assert meta["git"] is None  # the importing shell's repo says nothing about these files
    assert set(meta["files"]) == {"tweed-clean", "sub-x"}
    assert meta["created"].startswith(dt.datetime.fromtimestamp(1_700_000_000).strftime("%Y-%m-%dT%H:%M"))


def test_import_copy_keeps_source_and_does_not_move_latest(root, repo, tmp_path, capsys):
    run("new", "current")
    latest = os.path.realpath(root / "erhu" / "latest")
    src = old_dir(tmp_path)
    run("import", str(src), "--copy", "--feature", "old-thing")
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert src.exists() and out.endswith("-old-thing")
    assert os.path.realpath(root / "erhu" / "latest") == latest


def aged(run_dir, days):
    import datetime as dt
    p = os.path.join(run_dir, "work", "run.json")
    with open(p) as f:
        m = json.load(f)
    m["created"] = (dt.datetime.now() - dt.timedelta(days=days)).isoformat()
    with open(p, "w") as f:
        json.dump(m, f)


def three_runs(root, capsys):
    out = []
    for name in ("old", "kept", "new"):
        run("new", name)
        out.append(capsys.readouterr().out.strip())
    aged(out[0], 40)
    aged(out[1], 40)
    return out


def test_star_and_unstar(root, repo, capsys):
    run("new", "x")
    d = capsys.readouterr().out.strip()
    run("star")
    with open(os.path.join(d, "work", "run.json")) as f:
        assert json.load(f)["starred"] is True
    run("star", "--off")
    with open(os.path.join(d, "work", "run.json")) as f:
        assert json.load(f)["starred"] is False


def test_gc_dry_run_lists_old_unstarred_only(root, repo, capsys, monkeypatch):
    old, kept, new = three_runs(root, capsys)
    run("star", "--run", "kept")
    capsys.readouterr()
    run("gc")
    out = capsys.readouterr().out
    assert os.path.basename(old) in out
    assert os.path.basename(kept) not in out and os.path.basename(new) not in out
    assert os.path.isdir(old)


def test_gc_yes_discards_and_work_only_keeps_top(root, repo, capsys, monkeypatch):
    old, kept, new = three_runs(root, capsys)
    open(os.path.join(kept, "work", "big.f32"), "w").close()
    monkeypatch.setenv("PATH", "")  # no `trash`: falls back to <root>/.trash
    run("gc", "--yes", "--work-only")
    assert os.path.isfile(os.path.join(old, "notes.md")) and os.path.isfile(os.path.join(old, "work", "run.json"))
    assert not os.path.exists(os.path.join(kept, "work", "big.f32"))
    run("gc", "--yes")
    assert not os.path.exists(old) and not os.path.exists(kept) and os.path.isdir(new)
    assert any(p.name.startswith(os.path.basename(old)) for p in (root / ".trash").iterdir())


def test_gc_never_takes_latest(root, repo, capsys, monkeypatch):
    run("new", "only")
    d = capsys.readouterr().out.strip()
    aged(d, 400)
    monkeypatch.setenv("PATH", "")
    run("gc", "--yes")
    assert os.path.isdir(d)


def test_gc_work_only_keeps_what_cannot_be_rebuilt(root, repo, capsys, monkeypatch):
    run("new", "old")
    old = capsys.readouterr().out.strip()
    run("new", "current")
    capsys.readouterr()
    aged(old, 40)
    w = os.path.join(old, "work")
    for rel in ("play/a.wav", "layers/x.png", "axes/a.json", "dip/a.json", "renders/a.wav", "logs/render.log",
                "imported/d/render.cpp", "imported/d/out.f32", "imported/d/k.f64", "imported/d/a.wav", "analysis/note.txt"):
        os.makedirs(os.path.dirname(os.path.join(w, rel)), exist_ok=True)
        open(os.path.join(w, rel), "w").close()
    monkeypatch.setenv("PATH", "")
    run("gc", "--work-only", "--yes")
    left = sorted(os.path.relpath(os.path.join(d, f), w) for d, _, fs in os.walk(w) for f in fs)
    assert left == ["analysis/note.txt", "axes/a.json", "imported/d/a.wav", "imported/d/render.cpp", "layers/x.png",
                    "logs/render.log", "play/a.wav", "run.json"]
