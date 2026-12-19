"""PDFusion - a tiny GUI to merge PDFs from a folder in a chosen order.

Usage:  python pdfusion.py  [optional-start-folder]
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from pypdf import PdfReader, PdfWriter

ALL_PAGES = "all"


def find_pdfs(folder, recursive=False):
    """Return a sorted list of PDF paths in *folder*."""
    hits = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if name.lower().endswith(".pdf"):
                    hits.append(os.path.join(root, name))
    else:
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and name.lower().endswith(".pdf"):
                hits.append(path)
    return sorted(hits, key=lambda p: os.path.relpath(p, folder).lower())


def page_count(path):
    """Number of pages, or None if the file cannot be read."""
    try:
        return len(PdfReader(path).pages)
    except Exception:
        return None


def parse_pages(spec, total):
    """Turn a page spec like "1-3, 7, 10-" into a list of 0-based indices.

    Pages are 1-based and inclusive; "5-2" reverses that range. Raises
    ValueError with a human-readable message for anything invalid.
    """
    spec = (spec or "").strip()
    if not spec or spec.lower() in (ALL_PAGES, "*"):
        return list(range(total))

    def one(text, what):
        if not text.isdigit():
            raise ValueError(f'"{what}" is not a page number.')
        n = int(text)
        if not 1 <= n <= total:
            raise ValueError(f"Page {n} is out of range (document has {total}).")
        return n

    indices = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, _, end = (t.strip() for t in part.partition("-"))
            a = one(start, part) if start else 1
            b = one(end, part) if end else total
            step = 1 if a <= b else -1
            indices.extend(range(a - 1, b - 1 + step, step))
        else:
            indices.append(one(part, part) - 1)
    if not indices:
        raise ValueError("No pages selected.")
    return indices


class Entry:
    """One file in the merge list, with its page selection."""

    def __init__(self, path, total):
        self.path = path
        self.total = total          # None if the file is unreadable
        self.spec = ALL_PAGES

    def indices(self):
        return parse_pages(self.spec, self.total or 0)

    def out_pages(self):
        try:
            return len(self.indices())
        except ValueError:
            return 0

    def label(self, base):
        if self.total is None:
            return f"{base}   [unreadable]"
        if self.spec == ALL_PAGES:
            return f"{base}   [{self.total} p.]"
        return f"{base}   [pages {self.spec} → {self.out_pages()} of {self.total} p.]"


class PDFusion(tk.Tk):
    def __init__(self, start_folder=None):
        super().__init__()
        self.title("PDFusion - merge PDFs")
        self.geometry("980x580")
        self.minsize(820, 460)

        self.folder = ""
        self.available = []   # full paths, parallel to the left listbox
        self.entries = []     # Entry objects, parallel to the right listbox

        self._build_ui()

        if start_folder and os.path.isdir(start_folder):
            self._load_folder(start_folder)

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        pad = {"padx": 6, "pady": 4}

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Folder:").pack(side="left")
        self.folder_var = tk.StringVar(value="(none selected)")
        ttk.Label(top, textvariable=self.folder_var, foreground="#444").pack(
            side="left", padx=6, fill="x", expand=True
        )
        self.recursive_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            top, text="include subfolders", variable=self.recursive_var,
            command=self._rescan,
        ).pack(side="left", padx=6)
        ttk.Button(top, text="Choose folder...", command=self.choose_folder).pack(side="left")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, **pad)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(2, weight=1)
        body.rowconfigure(1, weight=1)

        ttk.Label(body, text="PDFs in folder (double-click to add)").grid(
            row=0, column=0, sticky="w")
        ttk.Label(body, text="Merge order (top = first, double-click = pages)").grid(
            row=0, column=2, sticky="w")

        self.list_avail = self._listbox(body, row=1, col=0)
        self.list_avail.bind("<Double-Button-1>", lambda e: self.add_selected())

        mid = ttk.Frame(body)
        mid.grid(row=1, column=1, padx=8)
        ttk.Button(mid, text="Add →", width=11, command=self.add_selected).pack(pady=3)
        ttk.Button(mid, text="Add all ⇒", width=11, command=self.add_all).pack(pady=3)
        ttk.Separator(mid, orient="horizontal").pack(fill="x", pady=10)
        ttk.Button(mid, text="← Remove", width=11, command=self.remove_selected).pack(pady=3)
        ttk.Button(mid, text="Clear", width=11, command=self.clear_selected).pack(pady=3)

        self.list_order = self._listbox(body, row=1, col=2)
        self.list_order.bind("<Double-Button-1>", lambda e: self.edit_pages())
        self.list_order.bind("<Delete>", lambda e: self.remove_selected())

        right = ttk.Frame(body)
        right.grid(row=1, column=3, padx=(8, 0))
        ttk.Button(right, text="↑ Up", width=11, command=lambda: self.move(-1)).pack(pady=3)
        ttk.Button(right, text="↓ Down", width=11, command=lambda: self.move(1)).pack(pady=3)
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=10)
        ttk.Button(right, text="Pages...", width=11, command=self.edit_pages).pack(pady=3)
        ttk.Button(right, text="All pages", width=11, command=self.reset_pages).pack(pady=3)
        ttk.Button(right, text="Duplicate", width=11, command=self.duplicate).pack(pady=3)
        ttk.Separator(right, orient="horizontal").pack(fill="x", pady=10)
        ttk.Button(right, text="Sort A-Z", width=11, command=self.sort_entries).pack(pady=3)
        ttk.Button(right, text="Reverse", width=11, command=self.reverse_entries).pack(pady=3)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.status = tk.StringVar(value="Choose a folder to start.")
        ttk.Label(bottom, textvariable=self.status, foreground="#444").pack(side="left")
        self.merge_btn = ttk.Button(
            bottom, text="Merge into one PDF...", command=self.merge, state="disabled")
        self.merge_btn.pack(side="right")

    def _listbox(self, parent, row, col):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=col, sticky="nsew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        box = tk.Listbox(frame, selectmode="extended", activestyle="none",
                         exportselection=False)
        box.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        sb.grid(row=0, column=1, sticky="ns")
        box.configure(yscrollcommand=sb.set)
        return box

    # ------------------------------------------------------------- folder
    def choose_folder(self):
        folder = filedialog.askdirectory(
            title="Select the folder containing your PDFs",
            initialdir=self.folder or os.getcwd())
        if folder:
            self._load_folder(folder)

    def _load_folder(self, folder):
        self.folder = folder
        self.folder_var.set(folder)
        self.entries.clear()
        self._refresh_order()
        self._rescan()

    def _rescan(self):
        """Reload the folder; files already in the merge list stay hidden."""
        if not self.folder:
            return
        try:
            found = find_pdfs(self.folder, self.recursive_var.get())
        except OSError as exc:
            messagebox.showerror("PDFusion", "Cannot read folder:\n%s" % exc)
            return
        used = {e.path for e in self.entries}
        self.available = [p for p in found if p not in used]
        self._refresh_available()

    # -------------------------------------------------------------- lists
    def _base(self, path):
        return os.path.relpath(path, self.folder) if self.folder else path

    def _refresh_available(self):
        self.list_avail.delete(0, "end")
        for path in self.available:
            self.list_avail.insert("end", self._base(path))
        self._update_status()

    def _refresh_order(self, keep=()):
        self.list_order.delete(0, "end")
        for entry in self.entries:
            self.list_order.insert("end", entry.label(self._base(entry.path)))
        for i in keep:
            self.list_order.selection_set(i)
        if keep:
            self.list_order.see(keep[0])
        self._update_status()

    def _take(self, path):
        """Move *path* out of the left list into the merge list."""
        if path in self.available:
            self.available.remove(path)
        self.entries.append(Entry(path, page_count(path)))

    def _give_back(self, path):
        """Put *path* back on the left, in sorted position, if no copy is left."""
        if any(e.path == path for e in self.entries):
            return
        if not self.folder or path in self.available:
            return
        if not os.path.exists(path):
            return
        self.available.append(path)
        self.available.sort(key=lambda p: self._base(p).lower())

    def _update_status(self):
        pages = sum(e.out_pages() for e in self.entries)
        self.status.set(
            f"{len(self.available)} PDF(s) left in folder  ·  "
            f"{len(self.entries)} in merge list  ·  {pages} page(s) in output")
        self.merge_btn.configure(state="normal" if self.entries else "disabled")

    # ------------------------------------------------------------ actions
    def add_selected(self):
        for path in [self.available[i] for i in self.list_avail.curselection()]:
            self._take(path)
        self._refresh_available()
        self._refresh_order()

    def add_all(self):
        for path in list(self.available):
            self._take(path)
        self._refresh_available()
        self._refresh_order()

    def remove_selected(self):
        for i in sorted(self.list_order.curselection(), reverse=True):
            path = self.entries.pop(i).path
            self._give_back(path)
        self._refresh_available()
        self._refresh_order()

    def clear_selected(self):
        paths = {e.path for e in self.entries}
        self.entries.clear()
        for path in paths:
            self._give_back(path)
        self._refresh_available()
        self._refresh_order()

    def duplicate(self):
        """Copy the highlighted rows, so one file can be used more than once."""
        idx = list(self.list_order.curselection())
        if not idx:
            return
        added = []
        for offset, i in enumerate(idx):
            src = self.entries[i]
            copy = Entry(src.path, src.total)
            copy.spec = src.spec
            self.entries.insert(i + offset + 1, copy)
            added.append(i + offset + 1)
        self._refresh_order(keep=added)

    def move(self, delta):
        idx = list(self.list_order.curselection())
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

    def sort_entries(self):
        self.entries.sort(key=lambda e: os.path.basename(e.path).lower())
        self._refresh_order()

    def reverse_entries(self):
        self.entries.reverse()
        self._refresh_order()

    # -------------------------------------------------------------- pages
    def edit_pages(self):
        idx = list(self.list_order.curselection())
        if not idx:
            messagebox.showinfo("PDFusion", "Select a file in the merge list first.")
            return
        chosen = [self.entries[i] for i in idx]
        unreadable = [e for e in chosen if e.total is None]
        if unreadable:
            messagebox.showerror(
                "PDFusion", "Cannot read: %s" % self._base(unreadable[0].path))
            return

        if len(chosen) == 1:
            head = "%s  (%d pages)" % (self._base(chosen[0].path), chosen[0].total)
        else:
            head = "%d files  (smallest has %d pages)" % (
                len(chosen), min(e.total for e in chosen))
        prompt = (
            f"{head}\n\n"
            'Which pages? e.g.  "1-3, 7, 10-"   ("all" for everything,\n'
            '"5-2" to reverse a range; pages may repeat)')

        preset = chosen[0].spec if len({e.spec for e in chosen}) == 1 else ALL_PAGES
        while True:
            answer = simpledialog.askstring(
                "Select pages", prompt, initialvalue=preset, parent=self)
            if answer is None:
                return
            try:
                for entry in chosen:
                    parse_pages(answer, entry.total)
            except ValueError as exc:
                messagebox.showerror("Select pages", str(exc), parent=self)
                preset = answer
                continue
            break

        spec = (answer or "").strip() or ALL_PAGES
        if spec.lower() in (ALL_PAGES, "*"):
            spec = ALL_PAGES
        for entry in chosen:
            entry.spec = spec
        self._refresh_order(keep=idx)

    def reset_pages(self):
        idx = list(self.list_order.curselection()) or range(len(self.entries))
        for i in idx:
            self.entries[i].spec = ALL_PAGES
        self._refresh_order(keep=list(idx))

    # -------------------------------------------------------------- merge
    def merge(self):
        if not self.entries:
            return
        out = filedialog.asksaveasfilename(
            title="Save merged PDF as",
            defaultextension=".pdf",
            filetypes=[("PDF file", "*.pdf")],
            initialdir=self.folder or os.getcwd(),
            initialfile="merged.pdf")
        if not out:
            return
        if os.path.abspath(out) in {os.path.abspath(e.path) for e in self.entries}:
            messagebox.showerror(
                "PDFusion", "The output file is also an input file. Please pick another name.")
            return

        writer = PdfWriter()
        try:
            for entry in self.entries:
                if entry.spec == ALL_PAGES:
                    writer.append(entry.path)
                else:
                    writer.append(entry.path, pages=entry.indices())
            with open(out, "wb") as fh:
                writer.write(fh)
        except Exception as exc:
            messagebox.showerror("PDFusion", "Merge failed:\n%s" % exc)
            return
        finally:
            writer.close()

        self.status.set("Saved: %s" % out)
        if messagebox.askyesno(
                "PDFusion",
                "Merged %d file(s) into:\n%s\n\nOpen the folder?" % (len(self.entries), out)):
            self._reveal(out)

    @staticmethod
    def _reveal(path):
        folder = os.path.dirname(os.path.abspath(path))
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)
            elif sys.platform == "darwin":
                os.system('open "%s"' % folder)
            else:
                os.system('xdg-open "%s"' % folder)
        except Exception:
            pass


if __name__ == "__main__":
    PDFusion(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()
