"""Regression tests for the portable project verification script."""

import os
import subprocess
from pathlib import Path

CHECK_SCRIPT_PATH = Path(__file__).parents[1] / "bin" / "check.ps1"
TEST_SCRIPT_PATH = Path(__file__).parents[1] / "bin" / "test.ps1"


def _prepare_ci_style_project(tmp_path: Path) -> tuple[Path, Path]:
    project_path = tmp_path / "project"
    scripts_path = project_path / "bin"
    fake_python_path = tmp_path / "fake-python"
    scripts_path.mkdir(parents=True)
    fake_python_path.mkdir()
    check_script_path = scripts_path / "check.ps1"
    check_script_path.write_text(CHECK_SCRIPT_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (scripts_path / "test.ps1").write_text(
        TEST_SCRIPT_PATH.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (fake_python_path / "python.cmd").write_text("@echo off\r\nexit /b 0", encoding="utf-8")
    return check_script_path, fake_python_path


def test_check_script_uses_path_python_without_virtual_environment(tmp_path: Path) -> None:
    """Runs checks in CI-style directories that do not contain ``.venv``."""
    check_script_path, fake_python_path = _prepare_ci_style_project(tmp_path)
    environment = os.environ | {"PATH": f"{fake_python_path}{os.pathsep}{os.environ['PATH']}"}
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(check_script_path)],
        cwd=check_script_path.parents[1],
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr
