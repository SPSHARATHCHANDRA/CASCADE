@echo off
echo Starting CASCADE Backend and Frontend...
start "CASCADE Backend" cmd /k "cd /d %~dp0backend && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
timeout /t 2 /nobreak >nul
start "CASCADE Frontend" cmd /k "cd /d %~dp0frontend && npm.cmd run dev"
echo.
echo CASCADE Backend: http://127.0.0.1:8000/docs
echo CASCADE Frontend: http://localhost:5173
