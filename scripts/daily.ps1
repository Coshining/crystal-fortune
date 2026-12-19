[CmdletBinding()]
param([string]$Date, [ValidateSet('daily','weekly','monthly','auto')][string]$Period = 'daily')
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    New-Item -ItemType Directory -Force -Path logs | Out-Null
    $options = @('--period', $Period.ToLowerInvariant())
    if ($Date) { $options += @('--date', $Date) }
    & uv run --no-project --python 3.11 --with-requirements requirements.txt -m fortune @options
    if ($LASTEXITCODE -ne 0) { throw 'Report failed. See logs/daily.log.' }
} finally {
    Pop-Location
}
