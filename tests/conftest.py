"""Shared helpers: real PDFs are generated with pypdf, no binary fixtures are stored."""

from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

MakePdf = Callable[..., Path]


def page_widths(path: Path) -> list[int]:
    """Return the width of every page; tests give each page a distinct width."""
    return [round(float(page.mediabox.width)) for page in PdfReader(path).pages]


@pytest.fixture
def make_pdf(tmp_path: Path) -> MakePdf:
    """Return a factory creating a PDF whose pages are 100, 101, ... points wide."""

    def factory(
        name: str,
        pages: int,
        *,
        first_width: int = 100,
        password: str | None = None,
        owner_only: bool = False,
    ) -> Path:
        writer = PdfWriter()
        for i in range(pages):
            writer.add_blank_page(width=first_width + i, height=200)
        if password is not None:
            # RC4 needs no optional dependency, unlike AES.
            writer.encrypt(
                "" if owner_only else password, owner_password=password, algorithm="RC4-128"
            )
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            writer.write(handle)
        return path

    return factory
