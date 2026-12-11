# Funções compartilhadas pelos scripts de bin/. Use com: . (Join-Path $PSScriptRoot "common.ps1")
$ErrorActionPreference = "Stop"
$projectPath = Split-Path -Parent $PSScriptRoot
# Os comandos usam caminhos relativos (src, tests, "."): fixar a raiz evita verde falso.
Set-Location -LiteralPath $projectPath

function Resolve-PythonPath {
    $candidates = @(
        (Join-Path $projectPath ".venv\Scripts\python.exe"),
        (Join-Path $projectPath ".venv/bin/python")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    $pythonCommand = Get-Command python, python3 -CommandType Application -ErrorAction Stop |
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
