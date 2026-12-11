. (Join-Path $PSScriptRoot "common.ps1")

Invoke-PythonCheck @("-m", "ruff", "format", "--check", ".")
Invoke-PythonCheck @("-m", "ruff", "check", ".")
Invoke-PythonCheck @("-m", "mypy")
Invoke-PythonCheck @((Join-Path (Join-Path $projectPath "scripts") "check_code_limits.py"))
& (Join-Path $PSScriptRoot "test.ps1")
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Invoke-PythonCheck @("-m", "pip", "wheel", ".", "--no-deps", "--wheel-dir", "build")
