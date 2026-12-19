from pathlib import Path

import pytest

from pdfusion.core import ALL_PAGES, Entry, normalize_spec, parse_pages


@pytest.mark.parametrize("spec", ["", "   ", None, "all", "ALL", " All ", "*"])
def test_all_pages_aliases(spec: str | None) -> None:
    assert parse_pages(spec, 4) == [0, 1, 2, 3]


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("1-3", [0, 1, 2]),
        ("7", [6]),
        ("3-", [2, 3, 4, 5, 6, 7, 8, 9]),
        ("-4", [0, 1, 2, 3]),
        ("-", list(range(10))),
        ("1-3, 7, 9-", [0, 1, 2, 6, 8, 9]),
        ("5-2", [4, 3, 2, 1]),
        ("1, 1, 3", [0, 0, 2]),
        ("2,,4", [1, 3]),
        (" 2 - 4 ", [1, 2, 3]),
        ("3-3", [2]),
        ("1,2,", [0, 1]),
    ],
)
def test_valid_specs(spec: str, expected: list[int]) -> None:
    assert parse_pages(spec, 10) == expected


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ("0", "out of range"),
        ("11", "out of range"),
        ("5-11", "out of range"),
        ("0-3", "out of range"),
        ("abc", "not a page number"),
        ("1-x", "not a page number"),
        ("1-2-3", "not a page number"),
        ("2.5", "not a page number"),
        ("²", "not a page number"),  # str.isdigit() accepts it, int() does not
        ("٣", "not a page number"),  # Arabic-Indic digit
        (",", "No pages selected"),
        (", ,", "No pages selected"),
    ],
)
def test_invalid_specs(spec: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_pages(spec, 10)


def test_page_zero_document_rejects_explicit_pages() -> None:
    assert parse_pages("all", 0) == []
    with pytest.raises(ValueError, match="out of range"):
        parse_pages("1", 0)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [(None, ALL_PAGES), ("", ALL_PAGES), (" * ", ALL_PAGES), ("ALL", ALL_PAGES), (" 1-3 ", "1-3")],
)
def test_normalize_spec(spec: str | None, expected: str) -> None:
    assert normalize_spec(spec) == expected


def test_entry_counts_and_labels(tmp_path: Path) -> None:
    path = tmp_path / "a.pdf"
    entry = Entry(path, 10)
    assert entry.out_pages() == 10
    assert entry.label("a.pdf") == "a.pdf   [10 p.]"
    entry.spec = "1-3, 9-"
    assert entry.indices() == [0, 1, 2, 8, 9]
    assert entry.label("a.pdf") == "a.pdf   [pages 1-3, 9- → 5 of 10 p.]"
    entry.spec = "50"
    assert entry.out_pages() == 0


def test_unreadable_entry_label(tmp_path: Path) -> None:
    entry = Entry(tmp_path / "bad.pdf", None)
    assert entry.label("bad.pdf") == "bad.pdf   [unreadable]"
    assert entry.out_pages() == 0
