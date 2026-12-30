[CmdletBinding()]
param([switch]$SkipModels, [switch]$SkipFFmpeg)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $options = @('setup')
    if ($SkipModels) { $options += '--skip-models' }
    if ($SkipFFmpeg) { $options += '--skip-ffmpeg' }
    if (Test-Path -LiteralPath $python -PathType Leaf) {
        & $python -B -m tools.operations @options
    } elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3.12 -B -m tools.operations @options
    } else {
        throw 'Install Python 3.12 x64 with the Windows Python launcher.'
    }
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
