from __future__ import annotations

from pathlib import Path

import pytest

from klex.config import ConfigError, Settings, load_settings


def test_defaults_match_the_pflichtenheft():
    s = Settings()
    assert s.mixing.delta_e_limit == 5.0
    assert s.mixing.unreachable_delta_e == 10.0
    assert s.mixing.lightness_offset == 5.0
    assert s.mixing.first_mix_ml == 50.0
    assert s.mixing.max_volume_ml == 100.0
    assert s.mixing.max_rounds == 6
    assert s.mixing.max_total_time_s == 600.0
    assert s.sensor.readings_per_measurement == 10
    assert len(s.channels.names) == 5


def test_values_can_change_through_a_file(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("KLEX_DATA_DIR", raising=False)
    file = tmp_path / "klex.toml"
    file.write_text(
        "[mixing]\nmax_rounds = 4\ndelta_e_limit = 3\n\n"
        '[channels]\nnames = ["c", "m", "y", "k", "white"]\n\n'
        '[paths]\ndata_dir = "/var/lib/klex"\n'
    )
    s = load_settings(file)
    assert s.mixing.max_rounds == 4
    assert s.mixing.delta_e_limit == 3.0
    assert isinstance(s.mixing.delta_e_limit, float)
    assert s.channels.names[4] == "white"
    assert s.paths.database == Path("/var/lib/klex/klex.sqlite3")
    # Untouched values keep their defaults.
    assert s.mixing.first_mix_ml == 50.0


def test_environment_selects_file_and_data_dir(tmp_path: Path, monkeypatch):
    file = tmp_path / "other.toml"
    file.write_text("[stirring]\nstir_time_s = 20\n")
    monkeypatch.setenv("KLEX_CONFIG", str(file))
    monkeypatch.setenv("KLEX_DATA_DIR", str(tmp_path / "data"))
    s = load_settings()
    assert s.stirring.stir_time_s == 20.0
    assert s.paths.data_dir == tmp_path / "data"


def test_default_file_in_data_dir_is_optional(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("KLEX_CONFIG", raising=False)
    monkeypatch.setenv("KLEX_DATA_DIR", str(tmp_path))
    assert load_settings() == Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    (tmp_path / "klex.toml").write_text("[mixing]\nmax_rounds = 2\n")
    assert load_settings().mixing.max_rounds == 2


@pytest.mark.parametrize(
    "text",
    [
        "[mixing]\nmax_round = 4\n",  # typo in a key
        "[mixng]\nmax_rounds = 4\n",  # typo in a table
        '[mixing]\nmax_rounds = "four"\n',
        "[mixing]\nmax_rounds = 4.5\n",
        '[channels]\nnames = ["a", "b"]\n',
        "[mixing]\nfirst_mix_ml = 150\n",
        "mixing = 3\n",
        "[mixing\n",
    ],
)
def test_bad_files_are_rejected(tmp_path: Path, text: str):
    file = tmp_path / "klex.toml"
    file.write_text(text)
    with pytest.raises(ConfigError):
        load_settings(file)


def test_missing_explicit_file_is_an_error(tmp_path: Path):
    with pytest.raises(ConfigError):
        load_settings(tmp_path / "nope.toml")
