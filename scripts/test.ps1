[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    New-Item -ItemType Directory -Force -Path logs | Out-Null
    $options = 'run --no-project --python 3.11 --with-requirements requirements.txt -m unittest discover -s tests -v'
    $run = Start-Process -FilePath uv -ArgumentList $options -WindowStyle Hidden -Wait -PassThru `
        -RedirectStandardError logs/tests.log -RedirectStandardOutput logs/tests-output.log
    Get-Content -LiteralPath logs/tests-output.log,logs/tests.log -Encoding UTF8
    if ($run.ExitCode -ne 0) { throw 'Schedule tests failed. See logs/tests.log.' }
} finally {
    Pop-Location
}
