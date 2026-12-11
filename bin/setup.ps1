$ErrorActionPreference = "Stop"
$projectPath = Split-Path -Parent $PSScriptRoot
$environmentPath = Join-Path $projectPath ".venv"
$lockPath = Join-Path (Join-Path $projectPath "requirements") "dev.lock"

if (-not (Test-Path -LiteralPath $environmentPath)) {
    py -3.13 -m venv $environmentPath
}

$pythonPath = Join-Path $environmentPath "Scripts\python.exe"
# Instala exatamente as versões e hashes do lockfile; o pacote entra sem resolver dependências.
& $pythonPath -m pip install --require-virtualenv --require-hashes -r $lockPath
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
& $pythonPath -m pip install --require-virtualenv --no-deps -e $projectPath
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
