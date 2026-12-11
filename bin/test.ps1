. (Join-Path $PSScriptRoot "common.ps1")

Invoke-PythonCheck @("-m", "coverage", "erase")
Invoke-PythonCheck @("-m", "coverage", "run", "-m", "pytest")
Invoke-PythonCheck @("-m", "coverage", "report", "--fail-under=80")
