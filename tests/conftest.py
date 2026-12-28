import os

import pytest

SIBLING = os.path.join(os.path.dirname(__file__), "..", "..", "dipstik", "dipstik.jl")


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    # never read the user's real ~/.config/soundcheck/config.toml
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


@pytest.fixture(autouse=True)
def dipstik_path(monkeypatch):
    # tests that run dipstik use $SOUNDCHECK_DIPSTIK, else a dipstik checkout next to this repo
    if not os.environ.get("SOUNDCHECK_DIPSTIK") and os.path.exists(SIBLING):
        monkeypatch.setenv("SOUNDCHECK_DIPSTIK", os.path.realpath(SIBLING))
