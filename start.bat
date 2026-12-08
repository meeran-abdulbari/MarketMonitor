@echo off
REM Shiny's Market Monitor — Windows startup (cold-start safe).
REM Creates venv on first run, bootstraps DB if absent, refreshes data,
REM runs the full test suite, builds the static HTML dashboard, and
REM launches Streamlit at http://localhost:8501.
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
)

if not exist "config\config.yaml" copy "config\config.example.yaml" "config\config.yaml" >nul
set PYTHONPATH=src

venv\Scripts\python.exe scripts\sync_local.py --skip-scrape --no-prompt
if errorlevel 1 (
    echo.
    echo ERROR: Refresh or tests failed. See logs\ for details.
    pause
    exit /b 1
)

echo.
echo Starting dashboard at http://localhost:8501 ...
venv\Scripts\python.exe -m streamlit run app.py
pause
