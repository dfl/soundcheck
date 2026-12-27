import json
import re

import pytest
from test_runs import repo, root, run, sine  # noqa: F401  (fixtures)


@pytest.fixture
def filled(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "pages")
    run("add", str(sine(tmp_path / "b.wav", 330)), "--as", "b")
    run("add", str(sine(tmp_path / "r.wav", 220)), "--as", "ref")
    run("add", str(sine(tmp_path / "a.wav", 220)), "--as", "a")
    d = (root / "erhu" / "latest").resolve()
    for name in ["02-wave.png", "01-stft.png"]:
        (d / name).write_bytes(b"\x89PNG fake")
    (d / "notes.md").write_text("# erhu: pages\n\n- h3 is <10 dB> low at 1.1 s\n")
    (d / "summary.md").write_text("# dipstik\n\n| file | status |\n|---|---|\n| a | PASS |\n")
    capsys.readouterr()
    return d


def page(d):
    return (d / "index.html").read_text()


def test_new_run_gets_a_page_and_instrument_page(root, repo, capsys):  # noqa: F811
    run("new", "first")
    d = (root / "erhu" / "latest").resolve()
    assert (d / "index.html").exists()
    assert (root / "erhu" / "index.html").exists()


def test_run_page_has_players_plots_notes_and_summary(filled, capsys):
    run("index")
    h = page(filled)
    assert h.index('src="work/play/ref.wav"') < h.index('src="work/play/a.wav"') < h.index('src="work/play/b.wav"')
    assert h.index('src="01-stft.png"') < h.index('src="02-wave.png"')
    assert "&lt;10 dB&gt;" in h and "<10 dB>" not in h       # notes escaped
    assert "<table" in h and "<td>PASS</td>" in h              # summary table rendered
    assert "<details" in h and "run.json" in h                 # settings collapsed at the bottom


def test_paths_are_relative(filled, root, capsys):  # noqa: F811
    run("index")
    assert str(root) not in page(filled).split("<details")[0]   # links work from any machine / copy


def test_listen_first_when_present(filled, tmp_path, capsys):
    (filled / "listen.wav").write_bytes(sine(tmp_path / "l.wav").read_bytes())
    run("index")
    h = page(filled)
    assert h.index('src="work/play/listen.wav"') < h.index('src="work/play/ref.wav"')


def test_instrument_page_lists_runs_newest_first(root, repo, tmp_path, capsys):  # noqa: F811
    run("new", "older")
    run("new", "newer")
    h = (root / "erhu" / "index.html").read_text()
    assert h.index("-newer/index.html") < h.index("-older/index.html")


def test_instrument_page_thumbnail(filled, root, capsys):  # noqa: F811
    run("index")
    h = (root / "erhu" / "index.html").read_text()
    assert f'src="{filled.name}/01-stft.png"' in h


def test_add_refreshes_page(filled, tmp_path, capsys):
    run("add", str(sine(tmp_path / "n.wav")), "--as", "ablate-noise0")
    assert 'src="work/play/ablate-noise0.wav"' in page(filled)


def test_open_dry_run_prints_page(filled, root, capsys):  # noqa: F811
    run("open", "--dry-run")
    assert capsys.readouterr().out.strip().endswith(f"{filled}/index.html")
    run("open", "--dry-run", "--inst-page")
    assert capsys.readouterr().out.strip().endswith("erhu/index.html")


def test_page_shows_git_and_render_commands(filled, capsys):
    meta_p = filled / "work" / "run.json"
    meta = json.loads(meta_p.read_text())
    meta["files"]["b"]["render"] = ["./render", "--pressure", "0.4"]
    meta_p.write_text(json.dumps(meta))
    run("index")
    h = page(filled)
    assert meta["git"]["sha"][:8] in h
    assert "./render --pressure 0.4" in h


def fake_layers(d):
    lay = d / "work" / "layers"
    lay.mkdir(parents=True, exist_ok=True)
    for n in ["ref.png", "a.png", "b.png", "changes-a.png", "changes-b.png"]:
        (lay / n).write_bytes(b"\x89PNG fake")
    meta = {"schema": 1, "base": "ref", "duration": 1.0, "hop_s": 0.005, "n_frames": 200, "f_min": 40.0, "f_max": 16000.0,
            "n_rows": 360, "floor_db": 65.0, "dead_db": 3.0, "colors": {"adds": "#ff29c7", "louder": "#ff8c1f", "same": "#8c9199",
            "quieter": "#3861d9", "lacks": "#66d1ff"},
            "files": [{"label": "ref", "image": "ref.png", "lag_s": 0.0, "gain_db": 0.0, "changes": None, "residue": None},
                      {"label": "a", "image": "a.png", "lag_s": 0.01, "gain_db": -1.5, "changes": "changes-a.png",
                       "change_shares": {"adds": {"share": 0.2, "band_hz": [500, 4000]}},
                       "residue": {"kind": "spectral", "gain_db": 12.0, "files": [{"name": "lacks", "file": "a-lacks.wav", "image": "changes-a-lacks.png"}, {"name": "adds", "file": "a-adds.wav"}]}},
                      {"label": "b", "image": "b.png", "lag_s": 0.0, "gain_db": 0.5, "changes": "changes-b.png", "residue": None}]}
    (lay / "layers.json").write_text(json.dumps(meta))
    axes = d / "work" / "axes"
    axes.mkdir(parents=True, exist_ok=True)
    (axes / "01-stft.png.json").write_text(json.dumps({"image": "01-stft.png", "width": 1000, "height": 500,
        "axes": [{"file": "a", "x": 50, "y": 20, "w": 400, "h": 200, "t0": 0, "t1": 1}]}))


def test_compare_panel_from_layers(filled, capsys):
    fake_layers(filled)
    run("index")
    h = page(filled)
    assert 'id="compare"' in h
    for n in ["work/layers/ref.png", "work/layers/a.png", "work/layers/changes-b.png"]:
        assert n in h
    data = json.loads(re.search(r'<script type="application/json" id="cmp-data">(.*?)</script>', h, re.DOTALL).group(1))
    srcs = {s["label"]: s for s in data["sources"]}
    assert srcs["a"]["src"] == "work/play/a.wav" and srcs["a"]["lag"] == 0.01 and srcs["a"]["gain_db"] == -1.5
    assert srcs["a lacks"]["src"] == "work/layers/a-lacks.wav" and srcs["a lacks"]["lag"] == 0
    assert data["axes"]["01-stft.png"]["axes"][0]["file"] == "a"


def test_no_compare_panel_without_layers(filled, capsys):
    run("index")
    assert 'id="compare"' not in page(filled)


def test_play_copies_are_24_bit(filled, capsys):
    import soundfile as sf
    run("index")
    for r in ["ref", "a", "b"]:
        assert sf.info(str(filled / "work" / "play" / f"{r}.wav")).subtype == "PCM_24"
    assert 'src="work/play/a.wav"' in page(filled)


def test_no_listen_section_when_compare_exists(filled, capsys):
    fake_layers(filled)
    run("index")
    h = page(filled)
    assert 'id="compare"' in h and "<h2>Listen</h2>" not in h


def test_listen_labels_sit_above_players(filled, capsys):
    run("index")
    h = page(filled)
    assert re.search(r"<label class=player><b>ref</b><audio", h)


def test_sections_collapse(filled, capsys):
    fake_layers(filled)
    run("index")
    h = page(filled)
    for name, title in [("compare", "Compare"), ("plots", "Plots"), ("notes", "Notes"), ("summary", "Summary")]:
        assert f'<details class=sec data-sec={name} open><summary><h2>{title}</h2></summary>' in h


def test_residue_highlight_image_on_page(filled, capsys):
    fake_layers(filled)
    run("index")
    assert 'data-k="chg-1-lacks" src="work/layers/changes-a-lacks.png"' in page(filled)
