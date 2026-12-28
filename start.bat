@echo off
setlocal
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo Initializing database and demo data...
.venv\Scripts\flask.exe seed-demo

echo.
echo Lumora Exchange is starting at http://localhost:5000
echo Demo logins: alex@lumora.demo / sophia@lumora.demo (DemoPass123!), admin@lumora.demo (ChangeMe123!)
echo.
.venv\Scripts\python.exe app.py
endlocal
