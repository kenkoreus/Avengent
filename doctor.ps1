[CmdletBinding()]
param([switch]$Online, [switch]$Tests, [switch]$Strict)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $options = @('doctor')
    if ($Online) { $options += '--online' }
    if ($Tests) { $options += '--tests' }
    if ($Strict) { $options += '--strict' }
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
