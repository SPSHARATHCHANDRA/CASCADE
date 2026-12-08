# Root startup script for CASCADE (Windows PowerShell)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "Starting CASCADE Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Cyan

$backendJob = Start-Process -FilePath "$root\backend\.venv\Scripts\python.exe" `
  -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
  -WorkingDirectory "$root\backend" -PassThru

$frontendJob = Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev" `
  -WorkingDirectory "$root\frontend" -PassThru

Write-Host "Backend PID: $($backendJob.Id) | Frontend PID: $($frontendJob.Id)" -ForegroundColor Green
Write-Host "Open http://localhost:5173 in your browser. Press Enter to stop both servers."
Read-Host | Out-Null

Stop-Process -Id $backendJob.Id -ErrorAction SilentlyContinue
Stop-Process -Id $frontendJob.Id -ErrorAction SilentlyContinue
