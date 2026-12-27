import json
import os
import shutil

import pytest
from test_runs import repo, root, run, sine  # noqa: F401  (fixtures)


@pytest.fixture
def filled(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "plots")
    run("add", str(sine(tmp_path / "x.wav", 330)), "--as", "b")
    run("add", str(sine(tmp_path / "r.wav", 220)), "--as", "ref")
    run("add", str(sine(tmp_path / "a.wav", 220, dur=1.5)), "--as", "a")
    run("add", str(sine(tmp_path / "n.wav", 220)), "--as", "ablate-noise0")
    capsys.readouterr()
    return (root / "erhu" / "latest").resolve()


def dry(capsys, *args):
    run("plot", "--dry-run", *args)
    return capsys.readouterr().out.split()


def dry_lines(capsys, *args):
    run("plot", "--dry-run", *args)
    return [line.split() for line in capsys.readouterr().out.strip().splitlines()]


def test_plot_calls_dipstik_with_files_in_role_order(filled, capsys, monkeypatch):
    monkeypatch.setenv("SOUNDCHECK_DIPSTIK", "/x/dipstik.jl")
    cmd = dry_lines(capsys)[0]
    assert cmd[:4] == ["julia", "--startup-file=no", "/x/dipstik.jl", "plot"]
    assert cmd[4] == "stft,wave,diff,ltas,changes"
    assert f"--out-dir={filled}" in cmd and "--numbered" in cmd
    files = [c for c in cmd if c.endswith(".wav")]
    assert [os.path.basename(f) for f in files] == ["ref.wav", "a.wav", "b.wav", "ablate-noise0.wav"]


def test_plot_passes_options_through(filled, capsys):
    cmd = dry(capsys, "--only", "wave", "--win", "10", "--f0", "220", "--zoom", "0.1@0.2", "--len", "1", "--channel", "left")
    assert cmd[4] == "wave"
    for flag in ["--win=10", "--f0=220", "--zoom=0.1@0.2", "--len=1", "--channel=left"]:
        assert flag in cmd


def test_plot_default_kinds_follow_the_run(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "one-file")
    run("add", str(sine(tmp_path / "r.wav", 220)), "--as", "ref")
    capsys.readouterr()
    assert dry(capsys)[4] == "stft,wave"
    run("add", str(sine(tmp_path / "a.wav", 220)), "--as", "a")
    capsys.readouterr()
    assert dry(capsys)[4] == "stft,wave,diff,ltas,changes"
    assert dry(capsys, "--f0", "220")[4] == "stft,wave,diff,ltas,env,changes"


def test_plot_writes_axes_and_runs_layers(filled, capsys):
    plot, layers = dry_lines(capsys)
    assert f"--axes-dir={filled}/work/axes" in plot
    assert layers[3] == "layers" and f"--out-dir={filled}/work/layers" in layers
    assert [os.path.basename(c) for c in layers if c.endswith(".wav")] == ["ref.wav", "a.wav", "b.wav", "ablate-noise0.wav"]


def test_plot_layers_get_window_floor_channel_len(filled, capsys):
    _, layers = dry_lines(capsys, "--win", "10", "--floor", "70", "--channel", "left", "--len", "1")
    for flag in ["--win=10", "--floor=70", "--channel=left", "--len=1"]:
        assert flag in layers


def test_plot_no_layers_for_one_file_or_only(root, repo, tmp_path, filled, capsys):  # noqa: F811
    assert len(dry_lines(capsys, "--only", "wave")) == 1
    run("new", "single")
    run("add", str(sine(tmp_path / "s.wav", 220)), "--as", "ref")
    capsys.readouterr()
    assert len(dry_lines(capsys)) == 1


def test_plot_passes_diff_and_env_options(filled, capsys):
    cmd = dry(capsys, "--range", "12", "--nh", "8", "--no-align")
    for flag in ["--range=12", "--nh=8", "--no-align"]:
        assert flag in cmd


def test_plot_needs_audio(root, repo, capsys):  # noqa: F811
    run("new", "empty")
    with pytest.raises(SystemExit):
        run("plot", "--dry-run")


@pytest.mark.skipif(shutil.which("julia") is None or not os.path.isfile(os.path.expanduser("~/work/dsp/dipstik/src/plot.jl")),
                    reason="needs julia and dipstik with plots")
def test_plot_writes_numbered_pngs_and_logs(filled, capsys):
    run("plot", "--only", "wave")
    assert (filled / "02-wave.png").stat().st_size > 0
    assert (filled / "work" / "logs" / "plot.log").exists()
    meta = json.loads((filled / "work" / "run.json").read_text())
    assert meta["commands"][-1]["cmd"][3] == "plot"
    top = set(os.listdir(filled))
    assert top <= {"index.html", "02-wave.png", "notes.md", "ref.wav", "a.wav", "b.wav", "ablate-noise0.wav", "work"}
