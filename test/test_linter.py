"""Tests for Lint.evaluate_source_code."""

import os
import subprocess
from types import SimpleNamespace

from robotics_application_manager.manager.lint.linter import Lint


def test_evaluate_source_code_without_pythonpath(tmp_path, monkeypatch):
    """evaluate_source_code should not raise KeyError when PYTHONPATH is unset."""
    sample = tmp_path / "sample.py"
    sample.write_text("x = 1\n", encoding="utf-8")

    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setattr(
        "robotics_application_manager.manager.lint.linter.glob.glob",
        lambda pattern: [str(sample)],
    )

    captured_envs = []

    def fake_run(cmd, capture_output=True, text=True, env=None):
        captured_envs.append(env)
        return SimpleNamespace(stdout="Your code has been rated at 10.00/10\n")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = Lint().evaluate_source_code(["sample.py"])
    assert isinstance(result, list)
    assert len(result) == 1
    assert captured_envs[0]["PYTHONPATH"] == "/workspace/code"


def test_evaluate_source_code_preserves_existing_pythonpath(tmp_path, monkeypatch):
    """evaluate_source_code should append /workspace/code to an existing PYTHONPATH."""
    sample = tmp_path / "sample.py"
    sample.write_text("x = 1\n", encoding="utf-8")

    monkeypatch.setenv("PYTHONPATH", "/custom/lib")
    monkeypatch.setattr(
        "robotics_application_manager.manager.lint.linter.glob.glob",
        lambda pattern: [str(sample)],
    )

    captured_envs = []

    def fake_run(cmd, capture_output=True, text=True, env=None):
        captured_envs.append(env)
        return SimpleNamespace(stdout="Your code has been rated at 10.00/10\n")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = Lint().evaluate_source_code(["sample.py"])
    assert isinstance(result, list)
    assert captured_envs[0]["PYTHONPATH"] == "/custom/lib:/workspace/code"


def test_evaluate_source_code_cleans_temp_file_on_subprocess_error(
    tmp_path, monkeypatch
):
    """Temp file created for pylint should be removed even if subprocess.run fails."""
    sample = tmp_path / "sample.py"
    sample.write_text("x = 1\n", encoding="utf-8")

    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setattr(
        "robotics_application_manager.manager.lint.linter.glob.glob",
        lambda pattern: [str(sample)],
    )

    seen_temp_paths = []

    def failing_run(cmd, capture_output=True, text=True, env=None):
        seen_temp_paths.append(cmd[1])
        assert os.path.exists(cmd[1])
        raise FileNotFoundError("pylint not installed")

    monkeypatch.setattr(subprocess, "run", failing_run)

    Lint().evaluate_source_code(["sample.py"])
    assert len(seen_temp_paths) == 1
    assert not os.path.exists(seen_temp_paths[0])
