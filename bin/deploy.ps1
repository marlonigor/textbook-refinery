. (Join-Path $PSScriptRoot "common.ps1")

& (Join-Path $PSScriptRoot "check.ps1")
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Invoke-PythonCheck @("-m", "pip", "wheel", ".", "--no-deps", "--wheel-dir", "dist")
