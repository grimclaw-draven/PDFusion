[Deutsch](README.de.md) | English

# PDFusion

A small desktop app to merge PDFs from a folder in any order, optionally taking only some pages from each file.

![PDFusion main window](assets/screenshot.png)

## Download (Windows)

Get `PDFusion.exe` from the [latest release](https://github.com/grimclaw-draven/PDFusion/releases/latest) and double-click it. No installation and no Python needed. Each release also contains `PDFusion.exe.sha256` to verify the download: put both files in one folder and run `sha256sum -c PDFusion.exe.sha256` (Linux, macOS, Git Bash), or compare it with `Get-FileHash PDFusion.exe` in PowerShell.

The file is not code-signed, so Windows SmartScreen may show "Windows protected your PC". Click **More info**, then **Run anyway**.

## Run from source

Needs Python 3.11 or newer with tkinter (included in the Windows installer from python.org; on Debian/Ubuntu install `python3-tk`).

```
pip install .
pdfusion                      # or: python -m pdfusion "C:\path\to\folder"
```

In a source checkout on Windows you can also double-click `PDFusion.bat`; it uses a local `.venv` if there is one and tells you if Python or pypdf is missing.

## Usage

1. **Choose folder...** scans it for `*.pdf` (tick *include subfolders* to go deeper).
2. Pick files on the left and **Add →** them (or double-click, or **Add all ⇒**). An added file disappears from the left list; **← Remove** puts it back.
3. Order the right-hand list with **↑ Up / ↓ Down** (multi-select works), or use **Sort A-Z** / **Reverse**. The top of the list becomes the first page.
4. **Pages...** (or double-click a row) sets which pages of that file to take. **All pages** resets it, **Duplicate** copies a row so one file can appear several times with different page ranges.
5. **Merge into one PDF...** asks for the output name. The status bar shows how many pages the result will have.

Damaged or password-protected files are marked `[unreadable]` and block the merge until they are removed. The output may not be one of the input files, and the result replaces an existing file only after it was written completely.

### Page specs

Pages are 1-based and inclusive, separated by commas:

| Spec             | Meaning                     |
|------------------|-----------------------------|
| `all` (or empty) | every page                  |
| `1-3`            | pages 1, 2 and 3            |
| `7`              | just page 7                 |
| `10-`            | page 10 to the end          |
| `-4`             | first page through page 4   |
| `1-3, 7, 10-`    | combined, in that order     |
| `5-2`            | pages 5, 4, 3, 2 (reversed) |
| `1, 1, 3`        | repeats page 1              |

Anything out of range or unparseable is rejected with a message, so you can correct it before merging.

## Development

```
python -m venv .venv
.venv\Scripts\activate                      # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt

ruff check .
ruff format --check .
mypy
pytest                                      # GUI tests are skipped without a display; core.py coverage is enforced

# --icon and --add-data are resolved relative to build/ (--specpath), hence the ../
pyinstaller --noconfirm --clean --onefile --windowed --name PDFusion --specpath build --paths src --icon ../src/pdfusion/assets/icon.ico --add-data "../src/pdfusion/assets;pdfusion/assets" src/pdfusion/__main__.py
```

The logic is in `src/pdfusion/core.py` and is fully tested (coverage threshold 95%). The tkinter UI (`gui.py`) is type-checked, linted and exercised by smoke tests that drive the real window (`tests/test_gui.py`, run under xvfb on Linux, skipped locally without a display), but it is left out of the coverage threshold. CI runs the checks on Windows and Linux; pushing a tag like `v1.0.1` builds the executable and publishes the release.

Stack: Python 3.11+, tkinter, pypdf; ruff, mypy (strict), pytest; PyInstaller; GitHub Actions.

## License

[MIT](LICENSE)
