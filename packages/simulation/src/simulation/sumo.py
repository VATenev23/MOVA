"""Thin wrappers around the SUMO command-line tools.

Every tool is called as a subprocess with an argument list (never through a
shell), so file names can't be interpreted as commands.

A worker can give the Sumo object a stop event (`stopping`). When the job is
cancelled or its lease is lost, the event is set and the running tool is
killed at once instead of finishing a run nobody will accept (brief §12.3).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path

STOP_CHECK_S = 0.2  # how often a running tool looks at the stop event


class SumoNotFoundError(RuntimeError):
    pass


class SumoStopped(RuntimeError):
    """The tool was killed because the stop event was set (job cancelled or lease lost)."""

    def __init__(self, tool: str):
        super().__init__(f"{tool} was stopped")
        self.tool = tool


class SumoToolError(RuntimeError):
    def __init__(self, tool: str, returncode: int, output: str):
        super().__init__(f"{tool} failed with exit code {returncode}:\n{output}")
        self.tool = tool
        self.returncode = returncode
        self.output = output


@dataclass(frozen=True)
class Sumo:
    """Location of a SUMO installation."""

    home: Path
    stop: threading.Event | None = field(default=None, compare=False, repr=False)

    def stopping(self, event: threading.Event) -> "Sumo":
        """The same installation, but every tool it runs is killed when `event` is set."""
        return replace(self, stop=event)

    @classmethod
    def find(cls) -> "Sumo":
        """Find SUMO via SUMO_HOME, the eclipse-sumo pip package, or `sumo` on PATH."""
        env_home = os.environ.get("SUMO_HOME")
        if env_home and _tool_path(Path(env_home), "sumo").exists():
            return cls(Path(env_home))
        try:
            import sumo  # eclipse-sumo wheel: `pip install eclipse-sumo`

            pip_home = Path(sumo.SUMO_HOME)
            if _tool_path(pip_home, "sumo").exists():
                return cls(pip_home)
        except ImportError:
            pass
        on_path = shutil.which("sumo")
        if on_path and _tool_path(Path(on_path).resolve().parent.parent, "sumo").exists():
            return cls(Path(on_path).resolve().parent.parent)
        raise SumoNotFoundError(
            "SUMO not found. Install it and set SUMO_HOME (see README)."
        )

    def tool(self, name: str) -> Path:
        path = _tool_path(self.home, name)
        if not path.exists():
            raise SumoNotFoundError(f"{name} not found at {path}")
        return path

    def run(self, name: str, args: list[str], cwd: Path | None = None) -> str:
        """Run a SUMO tool and return its combined output (warnings included)."""
        env = {**os.environ, "SUMO_HOME": str(self.home)}
        proc = subprocess.Popen(
            [str(self.tool(name)), *args],
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # SUMO prints UTF-8 (e.g. Cyrillic street names). text=True would
            # decode with the Windows code page and crash on a Western-locale
            # PC (Iveta's laptop, cp1252). A byte that still doesn't fit
            # becomes "?" in the log instead of stopping the run.
            encoding="utf-8",
            errors="replace",
        )
        while True:
            try:
                # Waiting in short steps loses no output (subprocess docs) and lets us check the event.
                stdout, stderr = proc.communicate(timeout=None if self.stop is None else STOP_CHECK_S)
                break
            except subprocess.TimeoutExpired:
                if self.stop.is_set():
                    proc.kill()
                    proc.communicate()
                    raise SumoStopped(name) from None
        output = stdout + stderr
        if proc.returncode != 0:
            raise SumoToolError(name, proc.returncode, output)
        return output

    def version(self) -> str:
        """First line of `sumo --version`, e.g. 'Eclipse SUMO sumo 1.28.0'."""
        return self.run("sumo", ["--version"]).splitlines()[0].strip()


def _tool_path(home: Path, name: str) -> Path:
    suffix = ".exe" if os.name == "nt" else ""
    return home / "bin" / f"{name}{suffix}"
