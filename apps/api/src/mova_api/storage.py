"""Files on the API's disk (brief §12.4): job inputs and each attempt's results.

    <storage_dir>/inputs/<sha256>                 a job input, named by its own hash
    <storage_dir>/attempts/<attempt_id>/<name>    a result file one attempt uploaded

Inputs are content-addressed: the same network or trip file is kept once,
and a file can't change without its name (hash) changing. Results go into a
folder per attempt, so a late upload from an old attempt can't mix with the
current one. The database keeps the hashes; these are only the bytes.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from .config import get_settings

ARTIFACT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
SHA256 = re.compile(r"[0-9a-f]{64}")
CHUNK = 1024 * 1024


class StorageError(ValueError):
    pass


def root() -> Path:
    return Path(get_settings().storage_dir)


def add_input(source: Path) -> str:
    """Copy a file into the input store and return its SHA-256."""
    digest = sha256_file(source)
    target = root() / "inputs" / digest
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return digest


def input_path(digest: str) -> Path:
    if not SHA256.fullmatch(digest):
        raise StorageError("not a SHA-256")
    return root() / "inputs" / digest


def save_artifact(attempt_id: UUID, name: str, stream: BinaryIO, expected_sha256: str, max_bytes: int) -> int:
    """Store one uploaded result file, refusing it unless its hash matches. Returns its size."""
    if not ARTIFACT_NAME.fullmatch(name):
        raise StorageError("artifact names are letters, digits, '.', '_' and '-' only")
    folder = root() / "attempts" / str(attempt_id)
    folder.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        while chunk := stream.read(CHUNK):
            size += len(chunk)
            if size > max_bytes:
                tmp.close()
                os.unlink(tmp.name)
                raise StorageError(f"artifact is larger than {max_bytes} bytes")
            digest.update(chunk)
            tmp.write(chunk)
    if digest.hexdigest() != expected_sha256:
        os.unlink(tmp.name)
        raise StorageError("artifact hash doesn't match what the worker declared")
    os.replace(tmp.name, folder / name)
    return size


def artifact_problem(attempt_id: UUID, artifact: dict) -> str | None:
    """Why a declared artifact can't be accepted, or None if it is stored as declared."""
    name = str(artifact.get("name", ""))
    if not ARTIFACT_NAME.fullmatch(name):
        return f"bad artifact name {name!r}"
    path = root() / "attempts" / str(attempt_id) / name
    if not path.exists():
        return f"{name} was not uploaded"
    if path.stat().st_size != artifact.get("size"):
        return f"{name}: size differs from the upload"
    if sha256_file(path) != artifact.get("sha256"):
        return f"{name}: hash differs from the upload"
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
