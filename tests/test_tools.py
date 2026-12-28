import json
import os
import shutil

import numpy as np
import pytest
import soundfile as sf
from test_runs import SR, repo, root, run, sine  # noqa: F401  (fixtures)

HAVE_DIPSTIK = shutil.which("julia") is not None and os.path.isfile(os.path.expanduser("~/work/dsp/dipstik/dipstik.jl"))


@pytest.fixture
def renders(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "renders")
    run("add", str(sine(tmp_path / "a.wav", 220)), "--as", "a")
    run("add", str(sine(tmp_path / "b.wav", 220)), "--as", "b")
    capsys.readouterr()
    return (root / "erhu" / "latest").resolve()


@pytest.fixture
def with_ref(renders, tmp_path, capsys):
    run("add", str(sine(tmp_path / "r.wav", 220)), "--as", "ref")
    capsys.readouterr()
    return renders


def out_of(capsys, *args):
    run(*args)
    return capsys.readouterr().out


# --- plot defaults: residual only for renders without a recording ---

def test_plot_adds_residual_for_renders_without_ref(renders, capsys):
    assert out_of(capsys, "plot", "--dry-run").split()[4] == "stft,wave,diff,ltas,residual,changes"


def test_plot_no_residual_with_ref(with_ref, capsys):
    assert "residual" not in out_of(capsys, "plot", "--dry-run").split()[4]


# --- dip ---

def test_dip_dry_run_one_command_per_role(with_ref, capsys, monkeypatch):
    monkeypatch.setenv("SOUNDCHECK_DIPSTIK", "/x/dipstik.jl")
    lines = out_of(capsys, "dip", "--dry-run", "--", "--freqs=220", "--partials").strip().splitlines()
    assert len(lines) == 3
    by_role = {os.path.basename(line.split()[3]): line for line in lines}
    assert "--reference" not in by_role["ref.wav"]
    assert f"--reference={with_ref}/ref.wav" in by_role["a.wav"]
    for line in lines:
        assert line.split()[:3] == ["julia", "--startup-file=no", "/x/dipstik.jl"]
        assert "--json" in line and "--freqs=220" in line and "--partials" in line


def test_dip_without_ref_compares_with_first_file(renders, capsys):
    lines = out_of(capsys, "dip", "--dry-run").strip().splitlines()
    by_role = {os.path.basename(line.split()[3]): line for line in lines}
    assert "--reference" not in by_role["a.wav"]
    assert f"--reference={renders}/a.wav" in by_role["b.wav"]


@pytest.mark.skipif(not HAVE_DIPSTIK, reason="needs julia and dipstik")
def test_dip_writes_json_and_summary(with_ref, capsys):
    run("dip")
    for role in ["ref", "a", "b"]:
        j = json.loads((with_ref / "work" / "dip" / f"{role}.json").read_text())
        assert j["status"] in ("PASS", "WARN", "FAIL")
    summary = (with_ref / "summary.md").read_text()
    assert "| ref |" in summary and "| a |" in summary and "| b |" in summary
    assert "cepstral" in summary
    assert (with_ref / "work" / "logs" / "dip.log").exists()


# --- listen ---

def test_listen_concatenates_loudness_matched(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "listen")
    loud = tmp_path / "loud.wav"
    t = np.arange(SR) / SR
    sf.write(loud, (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), SR, subtype="FLOAT")
    quiet = tmp_path / "quiet.wav"
    sf.write(quiet, (0.125 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), SR, subtype="FLOAT")
    run("add", str(loud), "--as", "ref")
    run("add", str(quiet), "--as", "a")
    capsys.readouterr()
    run("listen", "--gap", "0.5")
    d = (root / "erhu" / "latest").resolve()
    x, sr = sf.read(d / "listen.wav", always_2d=True)
    assert abs(len(x) / sr - 2.5) < 0.05
    first = x[: int(0.9 * sr), 0]
    second = x[int(1.6 * sr): int(2.4 * sr), 0]
    rms = lambda v: np.sqrt(np.mean(v**2))
    assert abs(20 * np.log10(rms(second) / rms(first))) < 1.0   # matched within 1 dB
    assert np.abs(x).max() <= 10 ** (-1 / 20) + 1e-3             # at most -1 dBFS
    meta = json.loads((d / "work" / "run.json").read_text())
    assert meta["listen"]["order"] == ["ref", "a"]
    assert abs(meta["listen"]["gain_db"]["a"] - meta["listen"]["gain_db"]["ref"] - 12.0) < 1.0


# --- exec and render ---

def test_exec_fills_placeholders_and_logs(renders, capsys):
    run("exec", "--", "sh", "-c", "echo {a} {run} > {work}/out.txt")
    txt = (renders / "work" / "out.txt").read_text().split()
    assert txt == [str(renders / "a.wav"), str(renders)]
    assert "out.txt" in (renders / "work" / "logs" / "exec.log").read_text()
    meta = json.loads((renders / "work" / "run.json").read_text())
    assert meta["commands"][-1]["name"] == "exec"


def test_exec_failure_is_an_error(renders):
    with pytest.raises(SystemExit):
        run("exec", "--", "sh", "-c", "exit 3")


def test_render_files_output_as_role(renders, tmp_path, capsys):
    src = sine(tmp_path / "rendered.wav", 330)
    run("render", "--as", "ablate-noise0", "--", "cp", str(src), "{out}")
    assert (renders / "ablate-noise0.wav").exists()
    assert (renders / "work" / "renders" / "ablate-noise0.wav").exists()
    meta = json.loads((renders / "work" / "run.json").read_text())
    f = meta["files"]["ablate-noise0"]
    assert f["render"][0] == "cp" and f["render"][-1].endswith("work/renders/ablate-noise0.wav")


def test_render_outdir_for_renderers_that_take_a_folder(renders, tmp_path, capsys):
    src = sine(tmp_path / "rendered.wav", 330)
    run("render", "--as", "c", "--", "sh", "-c", f"cp {src} {{outdir}}/c.wav")
    assert (renders / "c.wav").exists()


def test_render_needs_out_placeholder(renders):
    with pytest.raises(SystemExit):
        run("render", "--as", "c", "--", "true")


def test_render_rejects_raw_samples(renders, capsys):
    with pytest.raises(SystemExit):
        run("render", "--as", "c", "--", "python3", "-c",
            "import sys, array; array.array('f', [0.0] * 4800).tofile(open(sys.argv[1], 'wb'))", "{out}")
    err = capsys.readouterr().err
    assert "not a WAV" in err
    assert not (renders / "c.wav").exists()
