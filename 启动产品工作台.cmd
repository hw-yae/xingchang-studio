@echo off
setlocal
pushd "%~dp0"
echo Xingchang Studio   http://127.0.0.1:8766/
echo Keep this window open. Press Ctrl+C to stop.
python -X utf8 -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 studio.py serve --open
    goto finish
)
py -3 -X utf8 -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 studio.py serve --open
    goto finish
)
echo Install Python 3.11 or newer. See README.md.
pause
popd
exit /b 1
:finish
if errorlevel 1 pause
popd
endlocal
