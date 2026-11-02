"""Thin wrappers around the SUMO command-line tools.

Every tool is called as a subprocess with an argument list (never through a
shell), so file names can't be interpreted as commands.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class SumoNotFoundError(RuntimeError):
    pass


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

    @classmethod
    def find(cls) -> "Sumo":
        """Find SUMO via SUMO_HOME, falling back to `sumo` on PATH."""
        env_home = os.environ.get("SUMO_HOME")
        if env_home and _tool_path(Path(env_home), "sumo").exists():
            return cls(Path(env_home))
        on_path = shutil.which("sumo")
        if on_path:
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
        proc = subprocess.run(
            [str(self.tool(name)), *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
        )
        output = proc.stdout + proc.stderr
        if proc.returncode != 0:
            raise SumoToolError(name, proc.returncode, output)
        return output

    def version(self) -> str:
        """First line of `sumo --version`, e.g. 'Eclipse SUMO sumo 1.28.0'."""
        return self.run("sumo", ["--version"]).splitlines()[0].strip()


def _tool_path(home: Path, name: str) -> Path:
    suffix = ".exe" if os.name == "nt" else ""
    return home / "bin" / f"{name}{suffix}"
