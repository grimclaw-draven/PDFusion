Deutsch | [English](README.md)

# PDFusion

Eine kleine Desktop-App, die PDFs aus einem Ordner in beliebiger Reihenfolge zu einer Datei zusammenführt, auf Wunsch mit nur einzelnen Seiten je Datei.

![PDFusion Hauptfenster](assets/screenshot.png)

## Download (Windows)

`PDFusion.exe` aus dem [neuesten Release](https://github.com/grimclaw-draven/PDFusion/releases/latest) herunterladen und per Doppelklick starten. Es ist weder eine Installation noch Python nötig. Jedes Release enthält außerdem `PDFusion.exe.sha256`, um den Download zu prüfen: beide Dateien in einen Ordner legen und `sha256sum -c PDFusion.exe.sha256` ausführen (Linux, macOS, Git Bash) oder den Wert mit `Get-FileHash PDFusion.exe` in PowerShell vergleichen.

Die Datei ist nicht signiert, daher kann Windows SmartScreen die Meldung „Der Computer wurde durch Windows geschützt“ anzeigen. Auf **Weitere Informationen** und dann auf **Trotzdem ausführen** klicken.

## Aus dem Quellcode starten

Benötigt Python 3.11 oder neuer mit tkinter (im Windows-Installer von python.org enthalten; unter Debian/Ubuntu `python3-tk` installieren).

```
pip install .
pdfusion                      # oder: python -m pdfusion "C:\Pfad\zum\Ordner"
```

In einem Quellcode-Checkout unter Windows genügt auch ein Doppelklick auf `PDFusion.bat`; die Datei nutzt eine lokale `.venv`, falls vorhanden, und meldet, wenn Python oder pypdf fehlt.

## Bedienung

Die Oberfläche ist englisch; die Schaltflächen heißen wie unten angegeben.

1. **Choose folder...** durchsucht den Ordner nach `*.pdf` (mit *include subfolders* auch Unterordner).
2. Dateien links auswählen und mit **Add →** hinzufügen (oder Doppelklick, oder **Add all ⇒**). Eine hinzugefügte Datei verschwindet aus der linken Liste; **← Remove** stellt sie wieder her.
3. Die rechte Liste mit **↑ Up / ↓ Down** ordnen (Mehrfachauswahl funktioniert) oder **Sort A-Z** / **Reverse** nutzen. Der oberste Eintrag liefert die ersten Seiten.
4. **Pages...** (oder Doppelklick auf eine Zeile) legt fest, welche Seiten dieser Datei übernommen werden. **All pages** setzt das zurück, **Duplicate** kopiert eine Zeile, sodass dieselbe Datei mehrmals mit unterschiedlichen Seitenbereichen vorkommen kann.
5. **Merge into one PDF...** fragt nach dem Namen der Ausgabedatei. Die Statusleiste zeigt, wie viele Seiten das Ergebnis haben wird.

Beschädigte oder passwortgeschützte Dateien erscheinen als `[unreadable]` und verhindern das Zusammenführen, bis sie entfernt sind. Die Ausgabedatei darf keine der Eingabedateien sein, und eine vorhandene Datei wird erst ersetzt, wenn das Ergebnis vollständig geschrieben wurde.

### Seitenangaben

Seiten werden ab 1 gezählt, Bereiche schließen beide Enden ein, mehrere Angaben werden durch Kommas getrennt:

| Angabe             | Bedeutung                          |
|--------------------|------------------------------------|
| `all` (oder leer)  | alle Seiten                        |
| `1-3`              | die Seiten 1, 2 und 3              |
| `7`                | nur Seite 7                        |
| `10-`              | Seite 10 bis zum Ende              |
| `-4`               | erste Seite bis einschließlich 4   |
| `1-3, 7, 10-`      | kombiniert, in dieser Reihenfolge  |
| `5-2`              | die Seiten 5, 4, 3, 2 (umgekehrt)  |
| `1, 1, 3`          | wiederholt Seite 1                 |

Ungültige oder nicht vorhandene Seiten werden mit einer Meldung abgelehnt, sodass du sie vor dem Zusammenführen korrigieren kannst.

## Entwicklung

```
python -m venv .venv
.venv\Scripts\activate                      # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt

ruff check .
ruff format --check .
mypy
pytest                                      # GUI-Tests werden ohne Display übersprungen; Abdeckung von core.py wird erzwungen

# --icon und --add-data werden relativ zu build/ (--specpath) aufgelöst, daher das ../
pyinstaller --noconfirm --clean --onefile --windowed --name PDFusion --specpath build --paths src --icon ../src/pdfusion/assets/icon.ico --add-data "../src/pdfusion/assets:pdfusion/assets" src/pdfusion/__main__.py
```

Die Logik liegt in `src/pdfusion/core.py` und ist vollständig getestet (Abdeckungsschwelle 95 %). Die tkinter-Oberfläche (`gui.py`) wird auf Typen und Stil geprüft und von Smoke-Tests am echten Fenster ausgeführt (`tests/test_gui.py`, unter Linux mit xvfb, lokal ohne Display übersprungen), liegt aber außerhalb der Abdeckungsschwelle. Die CI führt die Prüfungen unter Windows und Linux aus; ein Tag wie `v1.0.1` baut die ausführbare Datei und veröffentlicht das Release.

Stack: Python 3.11+, tkinter, pypdf; ruff, mypy (strict), pytest; PyInstaller; GitHub Actions.

## Lizenz

[MIT](LICENSE)
