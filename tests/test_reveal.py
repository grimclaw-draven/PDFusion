import subprocess
import sys
from pathlib import Path

import pytest

from pdfusion.core import reveal_folder

NASTY_NAME = 'a"; touch pwned; echo "$(id)'


def test_reveal_passes_path_as_single_argument_on_posix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(args: list[str], **kwargs: object) -> None:
        calls.append((args, kwargs))

    folder = tmp_path / NASTY_NAME if sys.platform != "win32" else tmp_path / "with space"
    folder.mkdir()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", fake_run)

    reveal_folder(folder / "out.pdf")

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == ["xdg-open", str(folder.resolve())]
    assert "shell" not in kwargs


def test_reveal_uses_open_on_macos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", lambda args, **_kw: calls.append(args))

    reveal_folder(tmp_path / "out.pdf")

    assert calls == [["open", str(tmp_path.resolve())]]


def test_reveal_uses_startfile_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("os.startfile", opened.append, raising=False)

    reveal_folder(tmp_path / "out.pdf")

    assert opened == [tmp_path.resolve()]


def test_reveal_ignores_missing_file_manager(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", missing)

    reveal_folder(tmp_path / "out.pdf")  # must not raise
