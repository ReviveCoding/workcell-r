param(
    [string]$Destination,
    [string]$KitRoot = $PSScriptRoot,
    [switch]$Research,
    [switch]$VerifyOnly
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $KitRoot 'runtime\windows-python\python.exe'
$restore = Join-Path $KitRoot 'scripts\restore_portable_workspace.py'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The packaged Python runtime was not found under $KitRoot"
}
if (-not (Test-Path -LiteralPath $restore -PathType Leaf)) {
    throw "The restoration script was not found under $KitRoot"
}
if (-not $VerifyOnly -and -not $Destination) {
    throw 'Specify -Destination with a new working directory, or use -VerifyOnly.'
}

$arguments = @('--kit-root', $KitRoot)
if ($VerifyOnly) { $arguments += '--verify-only' }
if ($Destination) { $arguments += @('--destination', $Destination) }
if ($Research) { $arguments += '--research' }
$env:PYTHONDONTWRITEBYTECODE = '1'
& $python -I -B $restore @arguments
exit $LASTEXITCODE
