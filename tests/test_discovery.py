from pathlib import Path

import pytest

from pdfusion.core import find_pdfs, page_count

from .conftest import MakePdf


def test_find_pdfs_flat_is_sorted_case_insensitively_and_filters(
    tmp_path: Path, make_pdf: MakePdf
) -> None:
    make_pdf("B.pdf", 1)
    make_pdf("a.PDF", 1)
    make_pdf("c.Pdf", 1)
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "dir.pdf").mkdir()  # a folder that merely looks like a PDF
    make_pdf("sub/inner.pdf", 1)

    names = [p.name for p in find_pdfs(tmp_path)]

    assert names == ["a.PDF", "B.pdf", "c.Pdf"]


def test_find_pdfs_recursive_includes_subfolders(tmp_path: Path, make_pdf: MakePdf) -> None:
    make_pdf("top.pdf", 1)
    make_pdf("sub/inner.pdf", 1)
    make_pdf("sub/deeper/leaf.pdf", 1)

    found = find_pdfs(tmp_path, recursive=True)

    assert [p.relative_to(tmp_path).as_posix() for p in found] == [
        "sub/deeper/leaf.pdf",
        "sub/inner.pdf",
        "top.pdf",
    ]


def test_find_pdfs_empty_folder(tmp_path: Path) -> None:
    assert find_pdfs(tmp_path) == []
    assert find_pdfs(tmp_path, recursive=True) == []


def test_find_pdfs_missing_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(OSError, match=r"."):
        find_pdfs(tmp_path / "missing")


def test_page_count(make_pdf: MakePdf) -> None:
    assert page_count(make_pdf("three.pdf", 3)) == 3


def test_page_count_unreadable(tmp_path: Path, make_pdf: MakePdf) -> None:
    garbage = tmp_path / "garbage.pdf"
    garbage.write_bytes(b"this is not a pdf")
    assert page_count(garbage) is None
    assert page_count(tmp_path / "missing.pdf") is None
    assert page_count(make_pdf("locked.pdf", 2, password="secret")) is None


def test_page_count_owner_password_only_is_readable(make_pdf: MakePdf) -> None:
    assert page_count(make_pdf("owner.pdf", 2, password="secret", owner_only=True)) == 2
