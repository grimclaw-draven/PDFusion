"""GUI-free logic of PDFusion: file discovery, page specs and the merge itself."""

import contextlib
import os
import subprocess
import sys
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader, PdfWriter

ALL_PAGES = "all"
_ALL_ALIASES = frozenset({ALL_PAGES, "*"})


class MergeError(Exception):
    """A merge cannot be done; the message is meant to be shown to the user."""


def find_pdfs(folder: Path, *, recursive: bool = False) -> list[Path]:
    """Return the PDF files in *folder*, sorted by relative path (case-insensitive)."""
    hits: list[Path] = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            hits.extend(Path(root, name) for name in files if name.lower().endswith(".pdf"))
    else:
        hits.extend(
            path
            for path in folder.iterdir()
            if path.is_file() and path.name.lower().endswith(".pdf")
        )
    return sorted(hits, key=lambda p: str(p.relative_to(folder)).lower())


def page_count(path: Path) -> int | None:
    """Return the number of pages, or None if the file cannot be read.

    Damaged files and files that need a password count as unreadable.
    """
    try:
        return len(PdfReader(path).pages)
    except Exception:  # noqa: BLE001 - pypdf can raise many error types on malformed input
        return None


def parse_pages(spec: str | None, total: int) -> list[int]:
    """Turn a page spec like ``"1-3, 7, 10-"`` into a list of 0-based indices.

    Pages are 1-based and inclusive; ``"5-2"`` reverses that range. Raises
    ValueError with a human-readable message for anything invalid.
    """
    spec = (spec or "").strip()
    if not spec or spec.lower() in _ALL_ALIASES:
        return list(range(total))

    def one(text: str, what: str) -> int:
        if not (text.isascii() and text.isdigit()):
            msg = f'"{what}" is not a page number.'
            raise ValueError(msg)
        number = int(text)
        if not 1 <= number <= total:
            msg = f"Page {number} is out of range (document has {total})."
            raise ValueError(msg)
        return number

    indices: list[int] = []
    for raw_part in spec.split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            start, _, end = (t.strip() for t in part.partition("-"))
            first = one(start, part) if start else 1
            last = one(end, part) if end else total
            step = 1 if first <= last else -1
            indices.extend(range(first - 1, last - 1 + step, step))
        else:
            indices.append(one(part, part) - 1)
    if not indices:
        msg = "No pages selected."
        raise ValueError(msg)
    return indices


def normalize_spec(spec: str | None) -> str:
    """Return the canonical form of a page spec: ``"all"`` for empty/``*``/``all``."""
    spec = (spec or "").strip()
    return ALL_PAGES if spec.lower() in _ALL_ALIASES or not spec else spec


@dataclass(slots=True)
class Entry:
    """One file in the merge list, with its page selection."""

    path: Path
    total: int | None  # None if the file is unreadable
    spec: str = ALL_PAGES

    def indices(self) -> list[int]:
        """Return the selected pages as 0-based indices (ValueError if the spec is bad)."""
        return parse_pages(self.spec, self.total or 0)

    def out_pages(self) -> int:
        """Return how many pages this entry contributes (0 if the spec is invalid)."""
        try:
            return len(self.indices())
        except ValueError:
            return 0

    def label(self, base: str) -> str:
        """Return the text shown for this entry in the merge list."""
        if self.total is None:
            return f"{base}   [unreadable]"
        if self.spec == ALL_PAGES:
            return f"{base}   [{self.total} p.]"
        return f"{base}   [pages {self.spec} → {self.out_pages()} of {self.total} p.]"


def is_same_file(a: Path, b: Path) -> bool:
    """Tell whether two paths name the same file.

    Handles differing case on case-insensitive file systems, symlinks and hard links.
    """
    try:
        return a.samefile(b)
    except OSError:  # one of them does not exist (or cannot be inspected)
        return os.path.normcase(a.absolute()) == os.path.normcase(b.absolute())


def check_entries(entries: Sequence[Entry]) -> None:
    """Raise MergeError if the list cannot be merged (empty, unreadable, bad page spec)."""
    if not entries:
        msg = "There is nothing to merge."
        raise MergeError(msg)
    unreadable = sorted({e.path for e in entries if e.total is None})
    if unreadable:
        # Show the full path only where the plain file name would be ambiguous.
        counts = Counter(path.name for path in unreadable)
        names = "\n".join(str(p) if counts[p.name] > 1 else p.name for p in unreadable)
        msg = f"These files cannot be read (damaged or password-protected):\n{names}"
        raise MergeError(msg)
    for entry in entries:
        try:
            entry.indices()
        except ValueError as exc:
            msg = f"{entry.path.name}: {exc}"
            raise MergeError(msg) from exc


def merge_pdfs(entries: Sequence[Entry], output: Path) -> int:
    """Merge *entries* in order into *output* and return the number of pages written.

    The result is written to a temporary file next to *output* and moved into place
    only when complete, so a failure never leaves a truncated file or destroys an
    existing one.
    """
    check_entries(entries)
    if any(is_same_file(output, e.path) for e in entries):
        msg = "The output file is also an input file. Please pick another name."
        raise MergeError(msg)

    tmp = output.with_name(f".{output.name}.{uuid.uuid4().hex[:8]}.tmp")
    writer = PdfWriter()
    try:
        for entry in entries:
            pages = None if entry.spec == ALL_PAGES else entry.indices()
            writer.append(entry.path, pages=pages)
        count = len(writer.pages)
        with tmp.open("xb") as handle:
            writer.write(handle)
        tmp.replace(output)
    except Exception as exc:
        msg = f"Merge failed:\n{exc}"
        raise MergeError(msg) from exc
    finally:
        writer.close()
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return count


def reveal_folder(path: Path) -> None:
    """Open the folder containing *path* in the system file manager (best effort)."""
    folder = path.resolve().parent
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            os.startfile(folder)  # noqa: S606 - opens a folder, not an executable
        return
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    with contextlib.suppress(OSError):
        subprocess.run([opener, str(folder)], check=False)  # noqa: S603 - fixed program name, path passed as one argument
