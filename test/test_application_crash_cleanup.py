"""Tests for automatic cleanup when user application processes exit or crash."""


class FakeExitedProc:
    """Minimal Popen-like stub with a configurable poll() return value."""

    def __init__(self, returncode):
        self.pid = 9999
        self._returncode = returncode

    def poll(self):
        return self._returncode


def _enter_application_running(manager, processes):
    """Put Manager directly into application_running without needing ROS/workspace dirs."""
    manager.machine.set_state("application_running")
    manager.application_processes = list(processes)


def test_crashed_application_transitions_to_tools_ready_and_resets_sim(
    manager, monkeypatch
):
    """When all application processes exit, Manager stops sim and returns to tools_ready."""
    proc = FakeExitedProc(returncode=1)
    _enter_application_running(manager, [proc])

    calls = {"pause": 0, "reset": 0, "stop": 0}
    monkeypatch.setattr(
        manager, "pause_sim", lambda: calls.__setitem__("pause", calls["pause"] + 1)
    )
    monkeypatch.setattr(
        manager, "reset_sim", lambda: calls.__setitem__("reset", calls["reset"] + 1)
    )
    monkeypatch.setattr(
        "robotics_application_manager.manager.manager.stop_process_and_children",
        lambda p: calls.__setitem__("stop", calls["stop"] + 1),
    )

    manager.check_application_processes()

    assert manager.state == "tools_ready"
    assert manager.application_processes == []
    assert calls["pause"] == 1
    assert calls["reset"] == 1
    assert calls["stop"] == 0
    assert manager.consumer.last_message[0][0] == {"state": "tools_ready"}


def test_running_application_stays_application_running(manager, monkeypatch):
    """While any application process is still alive (poll() is None), keep running."""
    running = FakeExitedProc(returncode=None)
    exited = FakeExitedProc(returncode=1)
    _enter_application_running(manager, [running, exited])

    paused = []
    monkeypatch.setattr(manager, "pause_sim", lambda: paused.append(True))
    monkeypatch.setattr(manager, "reset_sim", lambda: paused.append(True))

    manager.check_application_processes()

    assert manager.state == "application_running"
    assert len(manager.application_processes) == 2
    assert paused == []


def test_check_application_processes_noop_outside_application_running(manager):
    """Outside application_running, check_application_processes does not transition."""
    manager.machine.set_state("tools_ready")
    manager.application_processes = [FakeExitedProc(returncode=1)]

    manager.check_application_processes()

    assert manager.state == "tools_ready"
    assert len(manager.application_processes) == 1
