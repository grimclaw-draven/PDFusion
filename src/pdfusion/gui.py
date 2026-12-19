"""The tkinter user interface of PDFusion."""

import contextlib
import ctypes
import dataclasses
import os
import sys
import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from pdfusion.core import (
    ALL_PAGES,
    Entry,
    MergeError,
    check_entries,
    find_pdfs,
    merge_pdfs,
    normalize_spec,
    page_count,
    parse_pages,
    reveal_folder,
)

APP_NAME = "PDFusion"
APP_USER_MODEL_ID = "grimclaw-draven.PDFusion"  # groups the taskbar button under our icon
ASSETS = Path(__file__).parent / "assets"  # package data: source checkout, wheel and exe
ICON_ICO = ASSETS / "icon.ico"
ICON_PNG = ASSETS / "icon.png"
_ICON_IMAGES: list[tk.PhotoImage] = []
BUTTON_WIDTH = 11
PAD_X = 6
PAD_Y = 4


def _selected(box: tk.Listbox) -> list[int]:
    """Return the indices of the highlighted rows (tkinter ships no type hints for this)."""
    return list(box.curselection())  # type: ignore[no-untyped-call]


def _set_app_user_model_id() -> None:
    """Give the process its own taskbar identity on Windows (no-op elsewhere).

    Without it a source checkout runs as python.exe and the taskbar groups the window
    under the Python icon. Must run before the first window is created.
    """
    if sys.platform != "win32":
        return
    with contextlib.suppress(AttributeError, OSError):  # cosmetic: the app works without it
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def apply_icon(window: tk.Tk, ico: Path = ICON_ICO, png: Path = ICON_PNG) -> bool:
    """Use the app icon for *window* and for every dialog opened later.

    Returns False, and leaves the default icon, if the icon is missing or cannot be loaded:
    a cosmetic problem must never stop the app from starting.
    """
    try:
        if sys.platform == "win32":
            window.iconbitmap(default=str(ico))  # type: ignore[no-untyped-call,unused-ignore]
        else:
            image = tk.PhotoImage(master=window, file=str(png))
            window.iconphoto(True, image)  # noqa: FBT003 - tkinter's own signature
            _ICON_IMAGES.append(image)  # keep a reference: tkinter deletes unreferenced images
    except tk.TclError:
        return False
    return True


class PDFusion(tk.Tk):
    """Main window: pick PDFs from a folder, order them, select pages, merge."""

    def __init__(self, start_folder: Path | None = None) -> None:
        """Build the window and optionally load *start_folder*."""
        _set_app_user_model_id()
        super().__init__()
        self.icon_applied = apply_icon(self)
        self.title("PDFusion - merge PDFs")
        self.geometry("980x580")
        self.minsize(820, 460)

        self.folder: Path | None = None
        self.available: list[Path] = []  # parallel to the left listbox
        self.entries: list[Entry] = []  # parallel to the right listbox

        self.folder_var = tk.StringVar(value="(none selected)")
        self.recursive_var = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Choose a folder to start.")
        self._build_ui()

        if start_folder is not None and start_folder.is_dir():
            self._load_folder(start_folder)

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", padx=PAD_X, pady=PAD_Y)
        ttk.Label(top, text="Folder:").pack(side="left")
        ttk.Label(top, textvariable=self.folder_var, foreground="#444").pack(
            side="left", padx=6, fill="x", expand=True
        )
        ttk.Checkbutton(
            top,
            text="include subfolders",
            variable=self.recursive_var,
            command=self._rescan,
        ).pack(side="left", padx=6)
        ttk.Button(top, text="Choose folder...", command=self.choose_folder).pack(side="left")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=PAD_X, pady=PAD_Y)
        self._build_body(body)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", padx=PAD_X, pady=PAD_Y)
        ttk.Label(bottom, textvariable=self.status, foreground="#444").pack(side="left")
        self.merge_btn = ttk.Button(
            bottom, text="Merge into one PDF...", command=self.merge, state="disabled"
        )
        self.merge_btn.pack(side="right")

    def _build_body(self, body: ttk.Frame) -> None:
        body.columnconfigure(0, weight=1)
        body.columnconfigure(2, weight=1)
        body.rowconfigure(1, weight=1)

        ttk.Label(body, text="PDFs in folder (double-click to add)").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(body, text="Merge order (top = first, double-click = pages)").grid(
            row=0, column=2, sticky="w"
        )

        self.list_avail = self._listbox(body, column=0)
        self.list_avail.bind("<Double-Button-1>", lambda _event: self.add_selected())

        mid = ttk.Frame(body)
        mid.grid(row=1, column=1, padx=8)
        self._button(mid, "Add →", self.add_selected)
        self._button(mid, "Add all ⇒", self.add_all)
        ttk.Separator(mid, orient="horizontal").pack(fill="x", pady=10)
        self._button(mid, "← Remove", self.remove_selected)
        self._button(mid, "Clear", self.clear_selected)

        self.list_order = self._listbox(body, column=2)
        self.list_order.bind("<Double-Button-1>", lambda _event: self.edit_pages())
        self.list_order.bind("<Delete>", lambda _event: self.remove_selected())

        right = ttk.Frame(body)
        right.grid(row=1, column=3, padx=(8, 0))
        self._button(right, "↑ Up", lambda: self.move(-1))
        self._button(right, "↓ Down", lambda: self.move(1))
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=10)
        self._button(right, "Pages...", self.edit_pages)
        self._button(right, "All pages", self.reset_pages)
        self._button(right, "Duplicate", self.duplicate)
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=10)
        self._button(right, "Sort A-Z", self.sort_entries)
        self._button(right, "Reverse", self.reverse_entries)

    @staticmethod
    def _button(parent: ttk.Frame, text: str, command: Callable[[], object]) -> None:
        ttk.Button(parent, text=text, width=BUTTON_WIDTH, command=command).pack(pady=3)

    @staticmethod
    def _listbox(parent: ttk.Frame, column: int) -> tk.Listbox:
        frame = ttk.Frame(parent)
        frame.grid(row=1, column=column, sticky="nsew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        box = tk.Listbox(frame, selectmode="extended", activestyle="none", exportselection=False)
        box.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        box.configure(yscrollcommand=scrollbar.set)
        return box

    # ------------------------------------------------------------- folder
    def choose_folder(self) -> None:
        """Ask for a folder and load it."""
        folder = filedialog.askdirectory(
            title="Select the folder containing your PDFs",
            initialdir=self.folder or Path.cwd(),
        )
        if folder:
            self._load_folder(Path(folder))

    def _load_folder(self, folder: Path) -> None:
        self.folder = folder
        self.folder_var.set(str(folder))
        self.entries.clear()
        self._refresh_order()
        self._rescan()

    def _rescan(self) -> None:
        """Reload the folder; files already in the merge list stay hidden."""
        if self.folder is None:
            return
        try:
            found = find_pdfs(self.folder, recursive=self.recursive_var.get())
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Cannot read folder:\n{exc}")
            return
        used = {e.path for e in self.entries}
        self.available = [p for p in found if p not in used]
        self._refresh_available()

    # -------------------------------------------------------------- lists
    def _base(self, path: Path) -> str:
        return os.path.relpath(path, self.folder) if self.folder else str(path)

    def _refresh_available(self) -> None:
        self.list_avail.delete(0, "end")
        for path in self.available:
            self.list_avail.insert("end", self._base(path))
        self._update_status()

    def _refresh_order(self, keep: Sequence[int] = ()) -> None:
        self.list_order.delete(0, "end")
        for entry in self.entries:
            self.list_order.insert("end", entry.label(self._base(entry.path)))
        for i in keep:
            self.list_order.selection_set(i)
        if keep:
            self.list_order.see(keep[0])
        self._update_status()

    def _take(self, path: Path) -> None:
        """Move *path* out of the left list into the merge list."""
        if path in self.available:
            self.available.remove(path)
        self.entries.append(Entry(path, page_count(path)))

    def _give_back(self, path: Path) -> None:
        """Put *path* back on the left, in sorted position, if no copy is left."""
        if any(e.path == path for e in self.entries):
            return
        if not self.folder or path in self.available:
            return
        if not path.exists():
            return
        self.available.append(path)
        self.available.sort(key=lambda p: self._base(p).lower())

    def _update_status(self) -> None:
        pages = sum(e.out_pages() for e in self.entries)
        self.status.set(
            f"{len(self.available)} PDF(s) left in folder  ·  "
            f"{len(self.entries)} in merge list  ·  {pages} page(s) in output"
        )
        self.merge_btn.configure(state="normal" if self.entries else "disabled")

    # ------------------------------------------------------------ actions
    def add_selected(self) -> None:
        """Move the highlighted files from the left list to the merge list."""
        for path in [self.available[i] for i in _selected(self.list_avail)]:
            self._take(path)
        self._refresh_available()
        self._refresh_order()

    def add_all(self) -> None:
        """Move every file from the left list to the merge list."""
        for path in list(self.available):
            self._take(path)
        self._refresh_available()
        self._refresh_order()

    def remove_selected(self) -> None:
        """Remove the highlighted rows from the merge list."""
        for i in sorted(_selected(self.list_order), reverse=True):
            path = self.entries.pop(i).path
            self._give_back(path)
        self._refresh_available()
        self._refresh_order()

    def clear_selected(self) -> None:
        """Empty the merge list."""
        paths = {e.path for e in self.entries}
        self.entries.clear()
        for path in paths:
            self._give_back(path)
        self._refresh_available()
        self._refresh_order()

    def duplicate(self) -> None:
        """Copy the highlighted rows, so one file can be used more than once."""
        idx = _selected(self.list_order)
        added = []
        for offset, i in enumerate(idx):
            self.entries.insert(i + offset + 1, dataclasses.replace(self.entries[i]))
            added.append(i + offset + 1)
        if added:
            self._refresh_order(keep=added)

    def move(self, delta: int) -> None:
        """Move the highlighted rows up (-1) or down (+1)."""
        idx = _selected(self.list_order)
        if not idx:
            return
        # Move the item closest to the edge we travel towards first.
        order = sorted(idx, reverse=delta > 0)
        if (delta < 0 and order[0] == 0) or (delta > 0 and order[0] == len(self.entries) - 1):
            return
        moved = []
        for i in order:
            j = i + delta
            self.entries[i], self.entries[j] = self.entries[j], self.entries[i]
            moved.append(j)
        self._refresh_order(keep=sorted(moved))

    def sort_entries(self) -> None:
        """Sort the merge list by file name."""
        self.entries.sort(key=lambda e: e.path.name.lower())
        self._refresh_order()

    def reverse_entries(self) -> None:
        """Reverse the merge list."""
        self.entries.reverse()
        self._refresh_order()

    # -------------------------------------------------------------- pages
    def edit_pages(self) -> None:
        """Ask which pages to take from the highlighted rows."""
        idx = _selected(self.list_order)
        if not idx:
            messagebox.showinfo(APP_NAME, "Select a file in the merge list first.")
            return
        chosen = [self.entries[i] for i in idx]
        totals = [e.total for e in chosen if e.total is not None]
        if len(totals) != len(chosen):
            unreadable = next(e for e in chosen if e.total is None)
            messagebox.showerror(APP_NAME, f"Cannot read: {self._base(unreadable.path)}")
            return

        if len(chosen) == 1:
            head = f"{self._base(chosen[0].path)}  ({totals[0]} pages)"
        else:
            head = f"{len(chosen)} files  (smallest has {min(totals)} pages)"
        prompt = (
            f"{head}\n\n"
            'Which pages? e.g.  "1-3, 7, 10-"   ("all" for everything,\n'
            '"5-2" to reverse a range; pages may repeat)'
        )

        preset = chosen[0].spec if len({e.spec for e in chosen}) == 1 else ALL_PAGES
        while True:
            answer = simpledialog.askstring(
                "Select pages", prompt, initialvalue=preset, parent=self
            )
            if answer is None:
                return
            try:
                for total in totals:
                    parse_pages(answer, total)
            except ValueError as exc:
                messagebox.showerror("Select pages", str(exc), parent=self)
                preset = answer
                continue
            break

        spec = normalize_spec(answer)
        for entry in chosen:
            entry.spec = spec
        self._refresh_order(keep=idx)

    def reset_pages(self) -> None:
        """Reset the highlighted rows (or all rows) to all pages."""
        idx = _selected(self.list_order) or list(range(len(self.entries)))
        for i in idx:
            self.entries[i].spec = ALL_PAGES
        self._refresh_order(keep=idx)

    # -------------------------------------------------------------- merge
    def merge(self) -> None:
        """Ask for an output file and merge the list into it."""
        if not self.entries:
            return
        try:
            check_entries(self.entries)
        except MergeError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return
        out = filedialog.asksaveasfilename(
            title="Save merged PDF as",
            defaultextension=".pdf",
            filetypes=[("PDF file", "*.pdf")],
            initialdir=self.folder or Path.cwd(),
            initialfile="merged.pdf",
        )
        if not out:
            return
        try:
            merge_pdfs(self.entries, Path(out))
        except MergeError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return

        self.status.set(f"Saved: {out}")
        if messagebox.askyesno(
            APP_NAME, f"Merged {len(self.entries)} file(s) into:\n{out}\n\nOpen the folder?"
        ):
            reveal_folder(Path(out))


def main(argv: Sequence[str] | None = None) -> None:
    """Start the application; an optional first argument is the start folder."""
    args = sys.argv[1:] if argv is None else list(argv)
    PDFusion(Path(args[0]) if args else None).mainloop()
