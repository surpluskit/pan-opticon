from panopticon.normalize.bills import base_print_no, find_bill_numbers


def test_finds_common_forms():
    text = "Support S1234, oppose A.5678-B; also Senate Bill No. 42 and assembly bill 7 and S 99A."
    assert find_bill_numbers(text) == ["S1234", "A5678B", "S42", "A7", "S99A"]


def test_ignores_lowercase_article_and_long_numbers():
    assert find_bill_numbers("a 2024 report on S123456 and ASAP 12") == []


def test_dedupes_and_base():
    assert find_bill_numbers("S1 S1 S1") == ["S1"]
    assert base_print_no("S1234A") == "S1234"
    assert base_print_no("A77") == "A77"
