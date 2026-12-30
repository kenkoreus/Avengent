[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $options = @('start')
    if ($CheckOnly) { $options += '--check-only' }
    if (Test-Path -LiteralPath $python -PathType Leaf) {
        & $python -B -m tools.operations @options
    } else {
        throw 'Missing .venv. Run setup.ps1 first.'
    }
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
