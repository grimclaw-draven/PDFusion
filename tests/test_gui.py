"""Smoke tests that drive the real PDFusion window with its dialogs replaced.

Only one window is created per test session and reset between tests: creating a second
``Tk()`` in the same process intermittently fails to initialise Tcl on Windows. The tests
are skipped locally when tkinter is not installed or there is no display; on CI (``CI`` is
set) that is an error, so they can never be skipped silently. Any other Tcl error fails.
"""

import ctypes
import dataclasses
import os
import re
import struct
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from .conftest import MakePdf, page_widths

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
except ImportError as exc:  # tkinter is optional in some Python builds
    if os.environ.get("CI"):
        raise
    pytest.skip(f"tkinter unavailable: {exc}", allow_module_level=True)

from pdfusion import gui

NO_DISPLAY_MARKERS = ("no display name", "couldn't connect to display", "no $display")


class Dialogs:
    """Records and scripts the message boxes and file dialogs used by the window."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.save_calls = 0
        self.answers: list[str | None] = []
        self.save_path = ""
        self.directory = ""
        self.revealed: list[Path] = []


@dataclasses.dataclass
class Startup:
    """What happened while the shared window was constructed (recorded by spies)."""

    events: list[str] = dataclasses.field(default_factory=list)
    icon_windows: list[tk.Tk] = dataclasses.field(default_factory=list)
    icon_results: list[bool] = dataclasses.field(default_factory=list)
    new_images: list[set[str]] = dataclasses.field(default_factory=list)


@pytest.fixture(scope="session")
def startup() -> Startup:
    return Startup()


def spy_on_startup(mp: pytest.MonkeyPatch, log: Startup) -> None:
    """Record, in order, the AppUserModelID call, the window creation and the icon call."""
    real_tk_init: Any = tk.Tk.__init__
    real_aumid = gui._set_app_user_model_id  # noqa: SLF001
    real_apply = gui.apply_icon

    def tk_init(self: tk.Tk, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        log.events.append("window")
        real_tk_init(self, *args, **kwargs)

    def aumid() -> None:
        log.events.append("aumid")
        real_aumid()

    def apply_icon(window: tk.Tk) -> bool:
        log.events.append("icon")
        before = set(window.tk.splitlist(window.tk.call("image", "names")))
        result = real_apply(window)
        after = set(window.tk.splitlist(window.tk.call("image", "names")))
        log.icon_windows.append(window)
        log.icon_results.append(result)
        log.new_images.append(after - before)  # empty if the image was already freed
        return result

    mp.setattr(tk.Tk, "__init__", tk_init)
    mp.setattr(gui, "_set_app_user_model_id", aumid)
    mp.setattr(gui, "apply_icon", apply_icon)


@pytest.fixture(scope="session")
def window(startup: Startup) -> Iterator[gui.PDFusion]:
    with pytest.MonkeyPatch.context() as mp:
        spy_on_startup(mp, startup)
        try:
            app = gui.PDFusion()
        except tk.TclError as exc:
            if not os.environ.get("CI") and any(m in str(exc).lower() for m in NO_DISPLAY_MARKERS):
                pytest.skip(f"no display available: {exc}")
            raise  # every other Tcl error is a real failure, also locally
    app.withdraw()  # before anything can map it: the window is never shown or focused
    yield app
    app.destroy()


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
    monkeypatch.setattr(filedialog, "askdirectory", lambda *_a, **_kw: state.directory)
    monkeypatch.setattr(messagebox, "showerror", lambda _t, msg, **_kw: state.errors.append(msg))
    monkeypatch.setattr(messagebox, "showinfo", lambda *_a, **_kw: None)
    monkeypatch.setattr(messagebox, "askyesno", lambda *_a, **_kw: True)
    monkeypatch.setattr(gui, "reveal_folder", state.revealed.append)
    return state


@pytest.fixture
def app(window: gui.PDFusion, tmp_path: Path, dialogs: Dialogs) -> gui.PDFusion:
    """The shared window, reset completely and pointed at this test's empty folder."""
    del dialogs  # only needs to be active
    window.recursive_var.set(value=False)
    for box in (window.list_avail, window.list_order):
        box.selection_clear(0, "end")
    window._load_folder(tmp_path)  # noqa: SLF001 - clears entries, files, lists and status
    window.update_idletasks()
    return window


def names(app: gui.PDFusion) -> list[str]:
    return [e.path.name for e in app.entries]


def avail(app: gui.PDFusion) -> list[str]:
    return list(app.list_avail.get(0, "end"))


def select(box: tk.Listbox, *rows: int) -> None:
    box.selection_clear(0, "end")
    for row in rows:
        box.selection_set(row)


def find_widget(root: tk.Misc, kind: type[Any], text: str) -> Any:  # noqa: ANN401
    stack = [root]
    while stack:
        widget = stack.pop()
        if isinstance(widget, kind) and widget.cget("text") == text:
            return widget
        stack.extend(widget.winfo_children())
    msg = f"no {kind.__name__} with text {text!r}"
    raise AssertionError(msg)


def trigger_binding(widget: tk.Misc, sequence: str) -> None:
    """Run the callback bound to *sequence*, as the event loop would.

    Real key and mouse events are not delivered to a withdrawn window, and the tests must
    never show a window or take the keyboard focus. So this asserts that the binding exists
    and calls the Tcl command behind it; tkinter passes the arguments through to the callback.
    """
    script = widget.bind(sequence)
    assert script, f"nothing is bound to {sequence}"
    match = re.search(r"\[(\S+) ", script)
    assert match, script
    widget.tk.call(match.group(1), "event")


def test_add_reorder_and_remove(tmp_path: Path, make_pdf: MakePdf, app: gui.PDFusion) -> None:
    for name in ("a.pdf", "b.pdf", "c.pdf"):
        make_pdf(name, 1)
    app._rescan()  # noqa: SLF001
    assert avail(app) == ["a.pdf", "b.pdf", "c.pdf"]
    assert app.folder == tmp_path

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
    select(app.list_order)
    app.move(-1)  # nothing selected: no-op
    assert names(app) == ["a.pdf", "b.pdf", "c.pdf"]

    select(app.list_order, 1)
    app.remove_selected()
    assert names(app) == ["a.pdf", "c.pdf"]
    assert avail(app) == ["b.pdf"]

    app.clear_selected()
    assert app.entries == []
    assert avail(app) == ["a.pdf", "b.pdf", "c.pdf"]


def test_sort_is_by_name_ignoring_case(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    for name in ("B.pdf", "a.pdf", "C.pdf"):
        make_pdf(name, 1)
    app._rescan()  # noqa: SLF001
    app.add_all()
    app.reverse_entries()
    assert names(app) == ["C.pdf", "B.pdf", "a.pdf"]

    app.sort_entries()

    assert names(app) == ["a.pdf", "B.pdf", "C.pdf"]
    assert app.list_order.get(0).startswith("a.pdf")


def test_duplicate_makes_an_independent_copy(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    make_pdf("a.pdf", 3)
    app._rescan()  # noqa: SLF001
    app.add_all()
    select(app.list_order, 0)

    app.duplicate()

    assert names(app) == ["a.pdf", "a.pdf"]
    assert app.entries[0] is not app.entries[1]
    app.entries[1].spec = "2"
    assert app.entries[0].spec == "all"
    assert app.list_order.selection_includes(1)  # the copy is highlighted
    assert not app.list_order.selection_includes(0)


def test_page_edit_applies_to_every_selected_row(
    make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 3)
    make_pdf("b.pdf", 4)
    make_pdf("c.pdf", 5)
    app._rescan()  # noqa: SLF001
    app.add_all()
    select(app.list_order, 0, 1)
    dialogs.answers = [" 2-3 "]

    app.edit_pages()

    assert [e.spec for e in app.entries] == ["2-3", "2-3", "all"]
    assert app.list_order.get(1) == "b.pdf   [pages 2-3 → 2 of 4 p.]"

    select(app.list_order, 0, 1)  # a spec valid for one file but not for the other is refused
    dialogs.answers = ["4", None]
    app.edit_pages()
    assert "out of range" in dialogs.errors[-1]
    assert [e.spec for e in app.entries] == ["2-3", "2-3", "all"]


def test_page_selection_and_merge_order(
    tmp_path: Path, make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 3, first_width=100)  # 100, 101, 102
    make_pdf("b.pdf", 2, first_width=200)  # 200, 201
    app._rescan()  # noqa: SLF001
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
    assert names(app) == ["a.pdf", "b.pdf"]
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
    tmp_path: Path, make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 3)
    app._rescan()  # noqa: SLF001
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
    tmp_path: Path, make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    make_pdf("good.pdf", 1)
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    app._rescan()  # noqa: SLF001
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


def test_merge_button_follows_the_merge_list(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    make_pdf("a.pdf", 1)
    app._rescan()  # noqa: SLF001
    assert str(app.merge_btn.cget("state")) == "disabled"

    app.add_all()
    assert str(app.merge_btn.cget("state")) == "normal"

    app.clear_selected()
    assert str(app.merge_btn.cget("state")) == "disabled"


def test_include_subfolders_checkbox_rescans(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    make_pdf("top.pdf", 1)
    make_pdf("sub/inner.pdf", 1)
    app._rescan()  # noqa: SLF001
    assert avail(app) == ["top.pdf"]

    find_widget(app, ttk.Checkbutton, "include subfolders").invoke()
    assert app.recursive_var.get()
    assert avail(app) == [str(Path("sub") / "inner.pdf"), "top.pdf"]

    find_widget(app, ttk.Checkbutton, "include subfolders").invoke()
    assert avail(app) == ["top.pdf"]


def test_choose_folder_button_loads_the_folder(
    tmp_path: Path, make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    other = tmp_path / "other"
    make_pdf("other/x.pdf", 1)
    dialogs.directory = str(other)

    find_widget(app, ttk.Button, "Choose folder...").invoke()

    assert app.folder == other
    assert app.folder_var.get() == str(other)
    assert avail(app) == ["x.pdf"]

    dialogs.directory = ""  # cancelled dialog keeps the current folder
    find_widget(app, ttk.Button, "Choose folder...").invoke()
    assert app.folder == other


def test_duplicate_rows_keep_the_file_out_of_the_left_list(
    make_pdf: MakePdf, app: gui.PDFusion
) -> None:
    make_pdf("a.pdf", 1)
    app._rescan()  # noqa: SLF001
    app.add_all()
    select(app.list_order, 0)
    app.duplicate()

    select(app.list_order, 0)
    app.remove_selected()
    assert names(app) == ["a.pdf"]
    assert avail(app) == []  # one copy is still in the merge list

    select(app.list_order, 0)
    app.remove_selected()
    assert avail(app) == ["a.pdf"]


def test_delete_key_removes_the_highlighted_row(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    make_pdf("a.pdf", 1)
    make_pdf("b.pdf", 1)
    app._rescan()  # noqa: SLF001
    app.add_all()
    select(app.list_order, 0)

    trigger_binding(app.list_order, "<Delete>")

    assert names(app) == ["b.pdf"]
    assert avail(app) == ["a.pdf"]


def test_double_click_adds_a_file(make_pdf: MakePdf, app: gui.PDFusion) -> None:
    make_pdf("a.pdf", 1)
    make_pdf("b.pdf", 1)
    app._rescan()  # noqa: SLF001
    select(app.list_avail, 0)

    trigger_binding(app.list_avail, "<Double-Button-1>")

    assert names(app) == ["a.pdf"]
    assert avail(app) == ["b.pdf"]


def test_double_click_on_a_merge_row_asks_for_pages(
    make_pdf: MakePdf, app: gui.PDFusion, dialogs: Dialogs
) -> None:
    make_pdf("a.pdf", 4)
    app._rescan()  # noqa: SLF001
    app.add_all()
    select(app.list_order, 0)
    dialogs.answers = ["1-2"]

    trigger_binding(app.list_order, "<Double-Button-1>")

    assert app.entries[0].spec == "1-2"


# ---------------------------------------------------------------- icon
ICO_SIZES = {16, 20, 24, 32, 40, 48, 64, 128, 256}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def ico_sizes(path: Path) -> set[int]:
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    sizes = set()
    for i in range(count):
        width, height, *_ = struct.unpack_from("<BB", data, 6 + 16 * i)
        assert width == height
        sizes.add(width or 256)
    return sizes


def test_icon_files_exist_and_are_valid() -> None:
    assert gui.ICON_ICO.is_file()
    assert ico_sizes(gui.ICON_ICO) == ICO_SIZES
    png = gui.ICON_PNG.read_bytes()
    assert png.startswith(PNG_SIGNATURE)
    assert struct.unpack(">II", png[16:24]) == (256, 256)


def class_icon(window: gui.PDFusion) -> int:
    """The big class icon (GCLP_HICON) that Tk sets for all windows on Windows."""
    get = ctypes.windll.user32.GetClassLongPtrW  # type: ignore[attr-defined,unused-ignore]
    get.restype = ctypes.c_void_p
    return int(get(int(window.wm_frame(), 16), -14) or 0)


def test_constructor_sets_up_taskbar_identity_then_window_then_icon(
    window: gui.PDFusion, startup: Startup
) -> None:
    assert startup.events == ["aumid", "window", "icon"]  # the ID must precede the window
    assert startup.icon_windows == [window]
    assert startup.icon_results == [True]
    assert window.icon_applied


@pytest.mark.skipif(sys.platform != "win32", reason="AppUserModelID exists on Windows only")
def test_taskbar_identity_is_set(window: gui.PDFusion) -> None:
    del window  # the process-wide ID is set by constructing it
    get = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID  # type: ignore[attr-defined,unused-ignore]
    value = ctypes.c_wchar_p()
    assert get(ctypes.byref(value)) == 0
    assert value.value == gui.APP_USER_MODEL_ID


@pytest.mark.skipif(sys.platform == "win32", reason="iconphoto is used off Windows only")
def test_icon_image_is_kept_alive(window: gui.PDFusion, startup: Startup) -> None:
    (created,) = startup.new_images
    assert len(created) == 1  # the image existed when apply_icon returned ...
    current = set(window.tk.splitlist(window.tk.call("image", "names")))
    assert created <= current  # ... and has not been freed since


@pytest.mark.skipif(sys.platform != "win32", reason="class icons are a Windows concept")
def test_apply_icon_changes_the_window_class_icon(window: gui.PDFusion, tmp_path: Path) -> None:
    # Tk keeps a default icon, so first switch to a different (invalid) file and
    # check that applying ours changes the icon the window class uses.
    broken = tmp_path / "broken.ico"
    broken.write_bytes(b"not an icon")
    window.iconbitmap(default=str(broken))  # type: ignore[no-untyped-call,unused-ignore]
    before = class_icon(window)
    assert gui.apply_icon(window)
    assert class_icon(window) not in (0, before)


def test_missing_icon_is_ignored(window: gui.PDFusion, tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    assert not gui.apply_icon(window, ico=missing, png=missing)
    broken = tmp_path / "broken"
    broken.write_bytes(b"not an image")
    gui.apply_icon(window, ico=broken, png=broken)  # may or may not fail, must not raise
    assert gui.apply_icon(window)  # still works afterwards
