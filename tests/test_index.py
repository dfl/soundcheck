import json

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
    assert h.index('src="ref.wav"') < h.index('src="a.wav"') < h.index('src="b.wav"')
    assert h.index('src="01-stft.png"') < h.index('src="02-wave.png"')
    assert "&lt;10 dB&gt;" in h and "<10 dB>" not in h       # notes escaped
    assert "<table" in h and "<td>PASS</td>" in h              # summary table rendered
    assert "<details" in h and "run.json" in h                 # settings collapsed at the bottom


def test_paths_are_relative(filled, root, capsys):  # noqa: F811
    run("index")
    assert str(root) not in page(filled).split("<details")[0]   # links work from any machine / copy


def test_listen_first_when_present(filled, tmp_path, capsys):
    (filled / "listen.wav").write_bytes(open(sine(tmp_path / "l.wav"), "rb").read())
    run("index")
    h = page(filled)
    assert h.index('src="listen.wav"') < h.index('src="ref.wav"')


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
    assert 'src="ablate-noise0.wav"' in page(filled)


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
