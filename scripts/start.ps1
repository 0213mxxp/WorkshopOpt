param([ValidateRange(1024,65535)][int]$Port = 8501)
$ErrorActionPreference = "Stop"
$activeListeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($activeListeners | Where-Object { $_.Port -eq $Port }) {
    throw "Port $Port is already in use. Stop the previous WorkshopOpt server or run scripts/start.ps1 -Port 8502, then open that new address."
}
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$projectPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create virtual environment.' }
}
& $projectPython -c 'import workshop_opt, streamlit, plotly'
if ($LASTEXITCODE -ne 0) {
    & $projectPython -m pip install -e '.[dev]'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
& $projectPython -m streamlit run app.py --server.address 127.0.0.1 --server.port $Port
