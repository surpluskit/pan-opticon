import base64
import io
import json
import zipfile

from panopticon.collectors import socrata as socrata_mod
from panopticon.collectors.legiscan import LegiScanCollector
from panopticon.collectors.openleg import OpenLegCollector
from panopticon.collectors.socrata import SocrataCollector
from panopticon.config import Source


def socrata_source(**opts):
    return Source(id="t", title="t", method="socrata", cadence="daily",
                  options={"domain": "data.example.gov", "dataset": "abcd-1234", **opts})


def test_socrata_keyset_pages_and_watermark(store, fake_session, monkeypatch):
    monkeypatch.setattr(socrata_mod, "PAGE_SIZE", 2)
    page1 = [{":id": "row-a", ":updated_at": "2026-01-01T00:00:00.000Z", "a": 1},
             {":id": "row-b", ":updated_at": "2026-01-03T00:00:00.000Z", "a": 2}]
    page2 = [{":id": "row-c", ":updated_at": "2026-01-02T00:00:00.000Z", "a": 3}]
    session = fake_session([page1, page2])
    snaps = SocrataCollector(socrata_source(filter="borough = '3'"), store, session).run()
    assert [s.rows for s in snaps] == [2, 1]
    assert snaps[0].path.endswith(".json.gz")
    assert session.calls[0][1]["$where"] == "(borough = '3')"
    assert session.calls[1][1]["$where"] == "(borough = '3') AND :id > 'row-b'"
    assert "$offset" not in session.calls[1][1]
    state = store.get_state("t")
    assert state["updated_at"] == "2026-01-03T00:00:00.000Z"
    assert "resume" not in state
    assert socrata_mod.rows_from_snapshot((store.root / snaps[1].path).read_bytes()) == page2

    # Next run is incremental.
    session2 = fake_session([[]])
    SocrataCollector(socrata_source(filter="borough = '3'"), store, session2).run()
    assert session2.calls[0][1]["$where"] == "(borough = '3') AND :updated_at > '2026-01-03T00:00:00.000Z'"


def test_socrata_resumes_after_interruption(store, fake_session, monkeypatch):
    monkeypatch.setattr(socrata_mod, "PAGE_SIZE", 1)
    first = fake_session([[{":id": "row-a", ":updated_at": "2026-01-05", "a": 1}]])
    SocrataCollector(socrata_source(), store, first).run(max_pages=1)
    state = store.get_state("t")
    assert "updated_at" not in state  # not complete yet
    assert state["resume"]["after_id"] == "row-a"

    second = fake_session([[{":id": "row-b", ":updated_at": "2026-01-04", "a": 2}], []])
    snaps = SocrataCollector(socrata_source(), store, second).run()
    assert second.calls[0][1]["$where"] == ":id > 'row-a'"
    assert snaps[0].path.endswith("page-00002.json.gz")
    final = store.get_state("t")
    assert final["updated_at"] == "2026-01-05"
    assert "resume" not in final


def test_openleg_paginates_and_hides_key(store, fake_session, monkeypatch):
    monkeypatch.setenv("OPENLEG_API_KEY", "secret")
    src = Source(id="ol", title="ol", method="openleg", cadence="daily",
                 options={"base_url": "https://leg.example/api/3", "env_key": "OPENLEG_API_KEY"})
    p1 = {"success": True, "total": 3, "offsetStart": 1, "offsetEnd": 2, "result": {"items": [{"x": 1}, {"x": 2}]}}
    p2 = {"success": True, "total": 3, "offsetStart": 3, "offsetEnd": 3, "result": {"items": [{"x": 3}]}}
    session = fake_session([p1, p2])
    collector = OpenLegCollector(src, store, session)
    collector.limiter.interval = 0
    snaps = collector.run()
    assert [s.rows for s in snaps] == [2, 1]
    assert session.calls[1][1]["offset"] == 3
    assert "/bills/updates/" in session.calls[0][0]
    assert all("key" not in (s.params or {}) for s in store.manifest("ol"))
    assert "to" in store.get_state("ol")


def make_zip(bills):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for b in bills:
            zf.writestr(f"NY/2025-2026_General_Assembly/bill/{b['bill_number']}.json", json.dumps({"bill": b}))
    return buf.getvalue()


def test_legiscan_skips_unchanged_sessions(store, fake_session, monkeypatch):
    monkeypatch.setenv("LEGISCAN_API_KEY", "k")
    src = Source(id="ls", title="ls", method="legiscan", cadence="weekly",
                 options={"base_url": "https://api.example/", "env_key": "LEGISCAN_API_KEY", "state": "NY"})
    zipped = base64.b64encode(make_zip([{"bill_id": 1, "bill_number": "S1"}])).decode()
    listing = {"status": "OK", "datasetlist": [{"session_id": 10, "dataset_hash": "h1", "access_key": "ak"}]}
    session = fake_session([listing, {"status": "OK", "dataset": {"zip": zipped}}])
    assert len(LegiScanCollector(src, store, session).run()) == 1

    session2 = fake_session([listing])
    assert LegiScanCollector(src, store, session2).run() == []
    assert len(session2.calls) == 1


def test_socrata_retries_dropped_connection(store, fake_session, monkeypatch):
    import requests

    monkeypatch.setattr(socrata_mod.time, "sleep", lambda s: None)
    session = fake_session([[]])
    real_get = session.get
    calls = {"n": 0}

    def flaky_get(url, params=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.exceptions.ChunkedEncodingError("Connection reset by peer")
        return real_get(url, params=params, timeout=timeout)

    session.get = flaky_get
    assert SocrataCollector(socrata_source(), store, session).run() == []
    assert calls["n"] == 2
