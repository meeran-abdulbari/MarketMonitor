@echo off
REM Shiny's Market Monitor — One-command Holy Grail local sync & launch.
REM 1. Ensures venv + dependencies + Playwright Chromium exist
REM 2. Fetches the 4 browser-only daily readings (WSJ Diary, $NAHL, $BPNYA, McClellan)
REM    with interactive manual-paste fallback if a site blocks automated reads
REM 3. Refreshes workbook, Yahoo prices, live Google Sheet, and VIX history
REM 4. Runs the full pytest suite (aborts rebuild on any failure)
REM 5. Rebuilds dashboard/static_data.json + dashboard/index.html
REM 6. Launches the Streamlit dashboard at http://localhost:8501
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo Creating virtual environment...
    where py >nul 2>nul && (py -3 -m venv venv) || (
        if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
            "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" -m venv venv
        ) else (
            python -m venv venv
        )
    )
    if errorlevel 1 (
        echo ERROR: Could not create Python virtual environment. Install Python 3.11+ with PATH enabled.
        pause
        exit /b 1
    )
    venv\Scripts\python.exe -m pip install -q --upgrade pip
    venv\Scripts\python.exe -m pip install -q -r requirements.txt
    echo Installing Playwright Chromium browser ^(one-time^)...
    venv\Scripts\python.exe -m playwright install chromium
)

if not exist "config\config.yaml" copy "config\config.example.yaml" "config\config.yaml" >nul
set PYTHONPATH=src

echo.
echo === Running Holy Grail Local Sync ===
venv\Scripts\python.exe scripts\sync_local.py %*
if errorlevel 1 (
    echo.
    echo ERROR: Local sync or tests failed. Dashboard rebuild was aborted.
    echo Inspect the latest log in logs\ for exact details.
    pause
    exit /b 1
)

echo.
echo Starting Shiny's Market Monitor at http://localhost:8501 ...
echo ^(Static Holy Grail HTML also saved to dashboard\index.html^)
venv\Scripts\python.exe -m streamlit run app.py
pause
