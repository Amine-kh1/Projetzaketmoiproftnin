@echo off
setlocal
cd /d "%~dp0"
set "SKILLMATCH_PROBE=from importlib.util import find_spec; import sys; sys.exit(not sys.version_info >= (3, 10) or not (find_spec('pypdf') or find_spec('pymupdf')))"
set "SKILLMATCH_API_PROBE=from importlib.util import find_spec; import sys; sys.exit(not sys.version_info >= (3, 10) or not (find_spec('pypdf') or find_spec('pymupdf')) or not all(find_spec(name) for name in ('fastapi', 'pydantic', 'uvicorn', 'cryptography')))"
set "SKILLMATCH_DEFAULTS=--port 0 --open --semantic-auto"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "%SKILLMATCH_API_PROBE%" >nul 2>nul
    if not errorlevel 1 goto venv
)
py -3 -c "%SKILLMATCH_API_PROBE%" >nul 2>nul
if not errorlevel 1 goto py
python -c "%SKILLMATCH_API_PROBE%" >nul 2>nul
if not errorlevel 1 goto python
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "%SKILLMATCH_PROBE%" >nul 2>nul
    if not errorlevel 1 goto venv
)
py -3 -c "%SKILLMATCH_PROBE%" >nul 2>nul
if not errorlevel 1 goto py
python -c "%SKILLMATCH_PROBE%" >nul 2>nul
if not errorlevel 1 goto python
set "SKILLMATCH_RUNTIME=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%SKILLMATCH_RUNTIME%" (
    "%SKILLMATCH_RUNTIME%" -c "import pypdf" >nul 2>nul
    if not errorlevel 1 goto bundled
)
echo Python 3.10+ et un lecteur PDF (pypdf ou PyMuPDF) sont requis. Suivez le README.md.
pause
exit /b 1

:venv
".venv\Scripts\python.exe" -X utf8 -m skillmatch %SKILLMATCH_DEFAULTS% %*
goto done
:py
py -3 -X utf8 -m skillmatch %SKILLMATCH_DEFAULTS% %*
goto done
:python
python -X utf8 -m skillmatch %SKILLMATCH_DEFAULTS% %*
goto done
:bundled
"%SKILLMATCH_RUNTIME%" -X utf8 -m skillmatch %SKILLMATCH_DEFAULTS% %*
:done
set "SKILLMATCH_EXIT=%errorlevel%"
if not "%SKILLMATCH_EXIT%"=="0" pause
exit /b %SKILLMATCH_EXIT%
