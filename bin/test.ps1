$ErrorActionPreference = "Stop"
$projectPath = Split-Path -Parent $PSScriptRoot

function Resolve-PythonPath {
    $virtualEnvironmentPython = Join-Path $projectPath ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $virtualEnvironmentPython -PathType Leaf) {
        return $virtualEnvironmentPython
    }

    $pythonCommand = Get-Command python -CommandType Application -ErrorAction Stop |
        Select-Object -First 1
    return $pythonCommand.Path
}

$pythonPath = Resolve-PythonPath

function Invoke-PythonCheck {
    param([string[]]$Arguments)

    & $pythonPath @Arguments
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

Invoke-PythonCheck @("-m", "coverage", "erase")
Invoke-PythonCheck @("-m", "coverage", "run", "-m", "pytest")
Invoke-PythonCheck @("-m", "coverage", "report", "--fail-under=80")
