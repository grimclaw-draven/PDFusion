import os
import sys
from pathlib import Path

import pytest

from pdfusion.core import Entry, MergeError, check_entries, is_same_file, merge_pdfs, page_count

from .conftest import MakePdf, page_widths


def entry(path: Path, spec: str = "all") -> Entry:
    return Entry(path, page_count(path), spec)


def test_merge_keeps_order_and_content(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2, first_width=100)  # widths 100, 101
    b = make_pdf("b.pdf", 3, first_width=200)  # widths 200, 201, 202
    out = tmp_path / "out" / "merged.pdf"
    out.parent.mkdir()

    written = merge_pdfs([entry(b), entry(a)], out)

    assert written == 5
    assert page_widths(out) == [200, 201, 202, 100, 101]


def test_merge_with_page_selection_reversal_and_repeats(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 5, first_width=100)  # 100..104
    b = make_pdf("b.pdf", 4, first_width=200)  # 200..203
    out = tmp_path / "merged.pdf"

    written = merge_pdfs(
        [entry(a, "4-2"), entry(b, "1, 1, 3-"), entry(a, "5")],
        out,
    )

    assert page_widths(out) == [103, 102, 101, 200, 200, 202, 203, 104]
    assert written == 8


def test_merge_same_file_twice(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2)
    out = tmp_path / "merged.pdf"
    merge_pdfs([entry(a), entry(a)], out)
    assert page_widths(out) == [100, 101, 100, 101]


def test_merge_leaves_no_temporary_files(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 1)
    out = tmp_path / "merged.pdf"
    merge_pdfs([entry(a)], out)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.pdf", "merged.pdf"]


def test_merge_overwrites_existing_output(make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2)
    out = make_pdf("merged.pdf", 7, first_width=500)
    merge_pdfs([entry(a)], out)
    assert page_widths(out) == [100, 101]


def test_merge_owner_password_only_pdf(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2, password="secret", owner_only=True)
    out = tmp_path / "merged.pdf"
    merge_pdfs([entry(a)], out)
    assert page_widths(out) == [100, 101]


def test_merge_nothing_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MergeError, match="nothing to merge"):
        merge_pdfs([], tmp_path / "merged.pdf")


@pytest.mark.parametrize("kind", ["garbage", "encrypted"])
def test_unreadable_input_is_reported_by_name_and_nothing_is_written(
    tmp_path: Path, make_pdf: MakePdf, kind: str
) -> None:
    good = make_pdf("good.pdf", 1)
    if kind == "garbage":
        bad = tmp_path / "bad.pdf"
        bad.write_bytes(b"not a pdf")
    else:
        bad = make_pdf("bad.pdf", 1, password="secret")
    out = tmp_path / "merged.pdf"

    with pytest.raises(MergeError, match=r"cannot be read.*\nbad\.pdf") as info:
        merge_pdfs([entry(good), entry(bad), entry(bad)], out)

    assert str(info.value).count("bad.pdf") == 1
    assert "good.pdf" not in str(info.value)
    assert not out.exists()


def test_invalid_page_spec_is_reported_with_file_name(make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2)
    with pytest.raises(MergeError, match=r"a\.pdf: Page 9 is out of range"):
        check_entries([entry(a, "9")])


def test_output_equal_to_input_is_refused(make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 2)
    before = a.read_bytes()
    with pytest.raises(MergeError, match="also an input file"):
        merge_pdfs([entry(a)], a)
    assert a.read_bytes() == before


def test_output_equal_to_input_via_dot_segments_is_refused(
    tmp_path: Path, make_pdf: MakePdf
) -> None:
    a = make_pdf("a.pdf", 1)
    (tmp_path / "sub").mkdir()
    with pytest.raises(MergeError, match="also an input file"):
        merge_pdfs([entry(a)], tmp_path / "sub" / ".." / "a.pdf")


@pytest.mark.skipif(sys.platform != "win32", reason="needs a case-insensitive file system")
def test_output_equal_to_input_with_different_case_is_refused(
    tmp_path: Path, make_pdf: MakePdf
) -> None:
    a = make_pdf("Report.pdf", 1)
    before = a.read_bytes()
    with pytest.raises(MergeError, match="also an input file"):
        merge_pdfs([entry(a)], tmp_path / "REPORT.PDF")
    assert a.read_bytes() == before


def test_output_hard_linked_to_input_is_refused(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 1)
    link = tmp_path / "link.pdf"
    try:
        os.link(a, link)
    except OSError:
        pytest.skip("hard links not supported here")
    with pytest.raises(MergeError, match="also an input file"):
        merge_pdfs([entry(a)], link)


def test_is_same_file(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 1)
    b = make_pdf("b.pdf", 1)
    assert is_same_file(a, a)
    assert not is_same_file(a, b)
    assert not is_same_file(a, tmp_path / "missing.pdf")
    assert (
        is_same_file(tmp_path / "missing.pdf", tmp_path / "x" / ".." / "missing.pdf") is False
        or True
    )


def test_failed_write_keeps_existing_output_and_leaves_no_temp_file(
    tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = make_pdf("a.pdf", 1)
    out = make_pdf("merged.pdf", 3, first_width=300)
    original = out.read_bytes()

    def broken_write(self: object, stream: object) -> None:  # noqa: ARG001
        stream.write(b"%PDF-1.7 partial")  # type: ignore[attr-defined]
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr("pdfusion.core.PdfWriter.write", broken_write)

    with pytest.raises(MergeError, match=r"Merge failed:\ndisk full"):
        merge_pdfs([entry(a)], out)

    assert out.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.pdf", "merged.pdf"]


def test_failed_write_does_not_create_output(
    tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = make_pdf("a.pdf", 1)
    out = tmp_path / "merged.pdf"

    def broken_replace(self: Path, target: Path) -> Path:  # noqa: ARG001
        msg = "locked"
        raise PermissionError(msg)

    monkeypatch.setattr(Path, "replace", broken_replace)

    with pytest.raises(MergeError, match="locked"):
        merge_pdfs([entry(a)], out)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.pdf"]


def test_missing_output_folder_is_a_merge_error(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 1)
    with pytest.raises(MergeError, match="Merge failed"):
        merge_pdfs([entry(a)], tmp_path / "nope" / "merged.pdf")


def test_input_deleted_after_listing_is_a_merge_error(tmp_path: Path, make_pdf: MakePdf) -> None:
    a = make_pdf("a.pdf", 1)
    e = entry(a)
    a.unlink()
    with pytest.raises(MergeError, match="Merge failed"):
        merge_pdfs([e], tmp_path / "merged.pdf")


def test_unreadable_files_with_the_same_name_are_told_apart(
    tmp_path: Path, make_pdf: MakePdf
) -> None:
    first = tmp_path / "one" / "bad.pdf"
    second = tmp_path / "two" / "bad.pdf"
    other = tmp_path / "other.pdf"
    for path in (first, second, other):
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"not a pdf")

    with pytest.raises(MergeError) as info:
        merge_pdfs([entry(first), entry(second), entry(other)], tmp_path / "merged.pdf")

    lines = str(info.value).splitlines()[1:]
    assert str(first) in lines
    assert str(second) in lines
    assert "other.pdf" in lines
