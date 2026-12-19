param([string]$Date, [switch]$Preview)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    New-Item -ItemType Directory -Force -Path logs | Out-Null
    $options = @()
    if ($Date) { $options += @('--date', $Date) }
    if ($Preview) { $options += '--preview' }
    & uv run --no-project --python 3.11 --with-requirements requirements.txt -m fortune @options
    if ($LASTEXITCODE -ne 0) { throw 'Daily report failed. See logs/daily.log.' }
} finally {
    Pop-Location
}
