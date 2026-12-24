# Start the School ERP API with auto-reload (includes /school/themes).
Set-Location $PSScriptRoot\backend
$env:BACKGROUND_WORKER = "true"
if (Test-Path .\.venv\Scripts\uvicorn.exe) {
  .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8001
} else {
  Write-Error "Run setup first: create backend/.venv and install requirements."
}