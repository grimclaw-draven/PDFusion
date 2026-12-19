@echo off
setlocal
rem Starts PDFusion from a source checkout. Double-click to run.

set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
set "PY=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"

"%PY%" -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 goto nopython
"%PY%" -c "import pypdf" >nul 2>&1
if errorlevel 1 goto nopypdf

"%PY%" -m pdfusion %*
if errorlevel 1 goto failed
exit /b 0

:nopython
echo Python 3.11 or newer was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
goto end

:nopypdf
echo The Python package "pypdf" is missing. Install it with:
echo     "%PY%" -m pip install pypdf
goto end

:failed
echo.
echo PDFusion stopped with an error, see above.

:end
echo.
pause
exit /b 1
