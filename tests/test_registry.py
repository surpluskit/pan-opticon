from panopticon.config import load_registry


def test_registry_loads_and_covers_all_counties():
    reg = load_registry()
    areas = {a for s in reg.values() for a in s.area}
    assert {"statewide", "nassau", "suffolk", "kings", "queens"} <= areas
    assert {s.layer for s in reg.values()} == {
        "companies", "bills", "lobbying", "campaign_finance", "contracts", "property"
    }


def test_foil_sources_name_a_request():
    for s in load_registry().values():
        if s.method == "foil":
            assert s.get("foil_request"), s.id
