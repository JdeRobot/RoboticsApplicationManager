import base64
import builtins
import io
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock


def _make_zip_b64(content: str) -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("academy.cpp", content)
    return "data:application/zip;base64," + base64.b64encode(buf.getvalue()).decode()


def _import_manager(monkeypatch):
    for mod in [
        "black",
        "psutil",
        "jedi",
        "transitions",
        "rest_framework",
        "robotics_application_manager.comms",
        "robotics_application_manager.libs",
        "robotics_application_manager.manager.editor",
        "robotics_application_manager.manager.lint",
        "robotics_application_manager.manager.launcher",
    ]:
        if mod not in sys.modules:
            monkeypatch.setitem(sys.modules, mod, MagicMock())

    # Prevent sys.path insert issues and import Manager
    import importlib

    return importlib.import_module("robotics_application_manager.manager.manager")


def test_skips_recompilation_when_cpp_code_unchanged(monkeypatch):
    manager_mod = _import_manager(monkeypatch)

    mgr = manager_mod.Manager.__new__(manager_mod.Manager)
    mgr.application_processes = []
    mgr.linter = MagicMock()
    mgr.linter.evaluate_source_code.return_value = [""]
    mgr.write_to_tool_terminal = MagicMock()
    mgr.tools_launcher = MagicMock()

    popen_calls = []

    def fake_popen(cmd, **kwargs):
        popen_calls.append(cmd)
        proc = MagicMock()
        proc.pid = 123
        proc.wait.return_value = 0
        return proc

    monkeypatch.setattr(manager_mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(manager_mod.signal, "SIGSTOP", 19, raising=False)
    monkeypatch.setattr(manager_mod.signal, "SIGCONT", 18, raising=False)
    monkeypatch.setattr(manager_mod.os, "listdir", lambda p: ["0", "ptmx"])
    monkeypatch.setattr(manager_mod.os, "mkdir", lambda p: None)
    monkeypatch.setattr(manager_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(manager_mod.os.path, "isfile", lambda p: True)
    monkeypatch.setattr(manager_mod.os.path, "isdir", lambda p: p == "/workspace/code/install")
    monkeypatch.setattr(manager_mod.shutil, "rmtree", lambda *a, **k: None)

    payload_v1 = _make_zip_b64("int main() { return 0; }")
    payload_v2 = _make_zip_b64("int main() { return 1; }")

    fake_zip_ctx = MagicMock()
    monkeypatch.setattr(manager_mod.zipfile, "ZipFile", lambda *a, **k: fake_zip_ctx)
    monkeypatch.setattr(builtins, "open", lambda *a, **k: io.BytesIO())

    event_v1 = SimpleNamespace(
        kwargs={"data": {"entrypoint": ["academy.cpp"], "linter": [], "code": payload_v1}}
    )

    # First run: compiles + launches (2 Popen calls)
    mgr.on_run_application(event_v1)
    assert len(popen_calls) == 2

    # Second run with identical code: skips compile, only launches (1 Popen call)
    mgr.on_run_application(event_v1)
    assert len(popen_calls) == 3

    # Third run with modified code: recompiles + launches (2 Popen calls)
    event_v2 = SimpleNamespace(
        kwargs={"data": {"entrypoint": ["academy.cpp"], "linter": [], "code": payload_v2}}
    )
    mgr.on_run_application(event_v2)
    assert len(popen_calls) == 5
