# PDFusion

A small tkinter GUI to merge PDFs from a folder in any order you like,
optionally taking only some pages from each file.

## Run

```
pip install -r requirements.txt      # only pypdf; tkinter ships with Python
python pdfusion.py                   # or: python pdfusion.py "C:\path\to\folder"
```

On Windows you can also just double-click `PDFusion.bat`.

## Use

1. **Choose folder...** – scans it for `*.pdf` (tick *include subfolders* to go deeper).
2. Pick files on the left and **Add →** them (or double-click, or **Add all**).
   An added file disappears from the left list; **← Remove** puts it back.
3. Order the right-hand list with **↑ Up / ↓ Down** (multi-select works),
   or use **Sort A-Z** / **Reverse**. Top of the list becomes the first page.
4. **Pages...** (or double-click a row) sets which pages of that file to take.
   **All pages** resets it, **Duplicate** copies a row so one file can appear
   several times with different page ranges.
5. **Merge into one PDF...** – choose the output name. The status bar shows how
   many pages the result will have.

### Page specs

Pages are 1-based and inclusive, separated by commas:

| Spec        | Meaning                          |
|-------------|----------------------------------|
| `all` (or empty) | every page                  |
| `1-3`       | pages 1, 2 and 3                 |
| `7`         | just page 7                      |
| `10-`       | page 10 to the end               |
| `-4`        | first page through page 4        |
| `1-3, 7, 10-` | combined, in that order        |
| `5-2`       | pages 5, 4, 3, 2 (reversed)      |
| `1, 1, 3`   | repeats page 1                   |

Anything out of range or unparseable is rejected with a message, so you can
correct it before merging.

The output file may not be one of the inputs; PDFusion refuses that to avoid
destroying a source file.
