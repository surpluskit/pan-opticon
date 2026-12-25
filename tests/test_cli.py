from click.testing import CliRunner

from panopticon import cli


def _pulled(monkeypatch, tmp_path, *args):
    seen = []

    class Fake:
        def __init__(self, src, store):
            self.src = src

        def run(self, max_pages=None):
            seen.append(self.src.id)
            return []

    monkeypatch.setenv("PANOPTICON_DATA", str(tmp_path))
    monkeypatch.setitem(cli.COLLECTORS, "socrata", Fake)
    result = CliRunner().invoke(cli.main, ["pull", *args])
    assert result.exit_code == 0, result.output
    return seen


def test_cadence_pull_skips_sources_without_a_loader(monkeypatch, tmp_path):
    assert _pulled(monkeypatch, tmp_path, "--cadence", "bimonthly") == ["nyc_elobbyist"]


def test_source_without_a_loader_can_be_pulled_by_name(monkeypatch, tmp_path):
    assert _pulled(monkeypatch, tmp_path, "ethics_lobbying_bimonthly") == ["ethics_lobbying_bimonthly"]
