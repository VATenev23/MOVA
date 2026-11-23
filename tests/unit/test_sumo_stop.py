"""A running SUMO tool is killed when the worker's stop event is set (brief §12.3), without SUMO.

A tiny stand-in for a SUMO installation: bin/sumo is a Python script.
"""

import os
import sys
import threading
import time

import pytest

from simulation.sumo import Sumo, SumoStopped, SumoToolError

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stand-in tool is a POSIX script")


def fake_home(tmp_path, body: str):
    tool = tmp_path / "bin" / "sumo"
    tool.parent.mkdir()
    tool.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    tool.chmod(0o755)
    return tmp_path


def test_a_normal_run_returns_its_output(tmp_path):
    sumo = Sumo(fake_home(tmp_path, "print('Eclipse SUMO sumo 1.28.0')")).stopping(threading.Event())
    assert sumo.version() == "Eclipse SUMO sumo 1.28.0"


def test_a_failing_tool_still_raises_its_error(tmp_path):
    sumo = Sumo(fake_home(tmp_path, "import sys; print('bad net'); sys.exit(3)"))
    with pytest.raises(SumoToolError) as error:
        sumo.run("sumo", [])
    assert error.value.returncode == 3 and "bad net" in error.value.output


def test_setting_the_stop_event_kills_a_long_run(tmp_path):
    stop = threading.Event()
    sumo = Sumo(fake_home(tmp_path, "import time; time.sleep(30)")).stopping(stop)
    threading.Timer(0.3, stop.set).start()
    started = time.monotonic()
    with pytest.raises(SumoStopped):
        sumo.run("sumo", [])
    assert time.monotonic() - started < 3  # killed, not left to sleep for 30 s


def test_stopping_doesnt_change_the_installation():
    a = Sumo(home=__import__("pathlib").Path("/x"))
    assert a.stopping(threading.Event()) == a  # the event isn't part of equality
