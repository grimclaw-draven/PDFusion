"""Smoke tests that drive the real PDFusion window with its dialogs replaced.

They need a display and tkinter. Locally they are skipped when either is missing; on CI
(``CI`` is set) a missing display or tkinter is an error, so they can never be skipped silently.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from .conftest import MakePdf, page_widths

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog

    from pdfusion import gui
except ImportError as exc:  # tkinter is optional in some Python builds
    if os.environ.get("CI"):
        raise
    pytest.skip(f"tkinter unavailable: {exc}", allow_module_level=True)


class Dialogs:
    """Records and scripts the message boxes and file dialogs used by the window."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.save_calls = 0
        self.answers: list[str | None] = []
        self.save_path = ""
        self.revealed: list[Path] = []


@pytest.fixture
def dialogs(monkeypatch: pytest.MonkeyPatch) -> Dialogs:
    state = Dialogs()

    def ask_string(*_args: object, **_kwargs: object) -> str | None:
        return state.answers.pop(0)

    def ask_save(*_args: object, **_kwargs: object) -> str:
        state.save_calls += 1
        return state.save_path

    monkeypatch.setattr(simpledialog, "askstring", ask_string)
    monkeypatch.setattr(filedialog, "asksaveasfilename", ask_save)
    monkeypatch.setattr(messagebox, "showerror", lambda _t, msg, **_kw: state.errors.append(msg))
    monkeypatch.setattr(messagebox, "showinfo", lambda *_a, **_kw: None)
    monkeypatch.setattr(messagebox, "askyesno", lambda *_a, **_kw: True)
    monkeypatch.setattr(gui, "reveal_folder", state.revealed.append)
    return state


AppFactory = Callable[[], gui.PDFusion]


@pytest.fixture
def make_app(
    tmp_path: Path, dialogs: Dialogs, capfd: pytest.CaptureFixture[str]
) -> Iterator[AppFactory]:
    del dialogs  # only needs to be active
    apps: list[gui.PDFusion] = []

    def factory() -> gui.PDFusion:
        try:
            # Tcl fails to initialise intermittently on Windows while pytest redirects the
            # standard handles, so the window is created with output capturing paused.
            with capfd.disabled():
                app = gui.PDFusion(tmp_path)
        except tk.TclError as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no display available: {exc}")
        app.withdraw()
        apps.append(app)
        return app

    yield factory
    for app in apps:
        app.destroy()


def names(app: gui.PDFusion) -> list[str]:
    return [e.path.name for e in app.entries]


def select(box: Any, *rows: int) -> None:  # noqa: ANN401 - tk.Listbox has no useful stubs here
    box.selection_clear(0, "end")
    for row in rows:
        box.selection_set(row)


def test_add_reorder_and_remove(tmp_path: Path, make_pdf: MakePdf, make_app: AppFactory) -> None:
    make_pdf("a.pdf", 1)
    make_pdf("b.pdf", 1)
    make_pdf("c.pdf", 1)
    app = make_app()
    assert list(app.list_avail.get(0, "end")) == ["a.pdf", "b.pdf", "c.pdf"]
    assert str(app.folder) == str(tmp_path)

    select(app.list_avail, 2)
    app.add_selected()
    app.add_all()
    assert names(app) == ["c.pdf", "a.pdf", "b.pdf"]
    assert app.available == []

    select(app.list_order, 2)
    app.move(-1)
    assert names(app) == ["c.pdf", "b.pdf", "a.pdf"]
    app.reverse_entries()
    assert names(app) == ["a.pdf", "b.pdf", "c.pdf"]
    app.move(-1)  # nothing selected: no-op
    app.sort_entries()

    select(app.list_order, 1)
    app.remove_selected()
    assert names(app) == ["a.pdf", "c.pdf"]
    assert list(app.list_avail.get(0, "end")) == ["b.pdf"]

    select(app.list_order, 0)
    app.duplicate()
    assert names(app) == ["a.pdf", "a.pdf", "c.pdf"]
    app.clear_selected()
    assert app.entries == []
    assert list(app.list_avail.get(0, "end")) == ["a.pdf", "b.pdf", "c.pdf"]


def test_page_selection_and_merge_order(
    tmp_path: Path, make_pdf: MakePdf, make_app: AppFactory, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 3, first_width=100)  # 100, 101, 102
    make_pdf("b.pdf", 2, first_width=200)  # 200, 201
    app = make_app()
    app.add_all()

    select(app.list_order, 0)
    dialogs.answers = ["9", "3-2"]  # invalid first, then valid
    app.edit_pages()
    assert len(dialogs.errors) == 1
    assert "out of range" in dialogs.errors[0]
    assert app.entries[0].spec == "3-2"
    assert app.list_order.get(0) == "a.pdf   [pages 3-2 → 2 of 3 p.]"

    select(app.list_order, 0, 1)
    app.move(1)  # blocked at the bottom edge: order stays
    select(app.list_order, 0)
    app.move(1)
    assert names(app) == ["b.pdf", "a.pdf"]

    out = tmp_path / "out" / "merged.pdf"
    out.parent.mkdir()
    dialogs.save_path = str(out)
    app.merge()

    assert page_widths(out) == [200, 201, 102, 101]
    assert dialogs.revealed == [out]
    assert str(out) in app.status.get()


def test_reset_pages_and_cancelled_dialogs(
    tmp_path: Path, make_pdf: MakePdf, make_app: AppFactory, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 3)
    app = make_app()
    app.add_all()
    select(app.list_order, 0)
    dialogs.answers = ["2"]
    app.edit_pages()
    assert app.entries[0].spec == "2"
    app.reset_pages()
    assert app.entries[0].spec == "all"

    dialogs.answers = [None]  # user cancels the page dialog
    app.edit_pages()
    assert app.entries[0].spec == "all"

    dialogs.save_path = ""  # user cancels the save dialog
    app.merge()
    assert dialogs.save_calls == 1
    assert not list(tmp_path.glob("merged*"))


def test_unreadable_file_blocks_the_merge(
    tmp_path: Path, make_pdf: MakePdf, make_app: AppFactory, dialogs: Dialogs
) -> None:
    make_pdf("good.pdf", 1)
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    app = make_app()
    app.add_all()
    assert "bad.pdf   [unreadable]" in app.list_order.get(0, "end")

    dialogs.save_path = str(tmp_path / "merged.pdf")
    app.merge()

    assert dialogs.save_calls == 0  # refused before asking for a file name
    assert len(dialogs.errors) == 1
    assert "bad.pdf" in dialogs.errors[0]
    assert not (tmp_path / "merged.pdf").exists()

    select(app.list_order, 0)  # the unreadable entry sorts first
    app.edit_pages()
    assert "Cannot read: bad.pdf" in dialogs.errors[-1]
