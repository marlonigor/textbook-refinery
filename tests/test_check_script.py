"""Testes de regressão para os scripts de verificação do projeto."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_PATH = Path(__file__).parents[1]
SCRIPT_NAMES = ("common.ps1", "check.ps1", "test.ps1")


def _prepare_ci_style_project(tmp_path: Path) -> tuple[Path, Path]:
    """Copia os scripts para um projeto sem ``.venv`` e cria um Python falso no PATH."""

    scripts_path = tmp_path / "project" / "bin"
    fake_python_path = tmp_path / "fake-python"
    scripts_path.mkdir(parents=True)
    fake_python_path.mkdir()
    for name in SCRIPT_NAMES:
        shutil.copy(PROJECT_PATH / "bin" / name, scripts_path / name)
    if sys.platform == "win32":
        (fake_python_path / "python.cmd").write_text("@echo off\r\nexit /b 0", encoding="utf-8")
    else:
        fake_python = fake_python_path / "python"
        fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_python.chmod(0o755)
    return scripts_path / "check.ps1", fake_python_path


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell 7 não instalado")
def test_check_script_runs_from_another_folder_without_virtual_environment(
    tmp_path: Path,
) -> None:
    """Executa as verificações sem ``.venv`` e fora da raiz, como no CI."""

    check_script_path, fake_python_path = _prepare_ci_style_project(tmp_path)
    environment = os.environ | {"PATH": f"{fake_python_path}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(check_script_path)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr


def test_code_limits_scan_project_source_from_any_folder(tmp_path: Path) -> None:
    """Rodar de outra pasta ainda acha ``src`` e reprova função longa."""

    project_path = tmp_path / "project"
    (project_path / "scripts").mkdir(parents=True)
    (project_path / "src").mkdir()
    shutil.copy(PROJECT_PATH / "scripts" / "check_code_limits.py", project_path / "scripts")
    long_body = "\n".join(f"    value_{index} = {index}" for index in range(25))
    (project_path / "src" / "modulo.py").write_text(
        f"def longa() -> None:\n{long_body}\n", encoding="utf-8"
    )

    result = subprocess.run(
        [sys.executable, str(project_path / "scripts" / "check_code_limits.py")],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 1
    assert "longa tem 26 linhas" in result.stdout
