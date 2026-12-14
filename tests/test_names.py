import pytest

from panopticon.normalize.names import (
    entity_match_key,
    looks_like_entity,
    name_similarity,
    normalize_address,
    normalize_entity_name,
    normalize_person_name,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("The Acme Holdings, L.L.C.", "ACME HOLDINGS LLC"),
        ("Acme Holdings Limited Liability Company", "ACME HOLDINGS LLC"),
        ("ACME HOLDINGS LLC", "ACME HOLDINGS LLC"),
        ("Smith & Jones, Incorporated", "SMITH AND JONES INC"),
        ("Main Street Realty Corporation", "MAIN STREET REALTY CORP"),
        ("Bay Partners, L.P.", "BAY PARTNERS LP"),
        ("Doe Law, P.L.L.C.", "DOE LAW PLLC"),
        ("Café Röyal Inc.", "CAFE ROYAL INC"),
    ],
)
def test_normalize_entity_name(raw, expected):
    assert normalize_entity_name(raw) == expected


def test_match_key_drops_legal_form():
    assert entity_match_key("Acme Holdings, L.L.C.") == entity_match_key("ACME HOLDINGS INC") == "ACME HOLDINGS"


def test_similarity():
    assert name_similarity("Acme Holdings LLC", "The Acme Holdings, L.L.C.") == 1.0
    assert name_similarity("Holdings Acme LLC", "Acme Holdings Inc") > 0.95
    assert name_similarity("Acme Holdings LLC", "Zenith Realty Corp") < 0.5


def test_address():
    assert normalize_address("123 North Main Street, Suite 400, Mineola NY 11501-1234") == (
        "123 N MAIN ST STE 400 MINEOLA NY 11501"
    )
    assert normalize_address("55 Fifth Avenue #12") == "55 5TH AVE STE 12"


def test_person_name_forms():
    assert normalize_person_name("SMITH, JOHN Q").key == "SMITH|JOHN|Q"
    assert normalize_person_name("John Q. Smith Jr.").key == "SMITH|JOHN|Q"
    assert normalize_person_name("O'Brien, Mary").last == "O BRIEN"


def test_looks_like_entity():
    assert looks_like_entity("123 Main St LLC")
    assert looks_like_entity("First Republic Bank")
    assert not looks_like_entity("SMITH, JOHN")
