"""HTTP client for the worker endpoints of the API (brief §13.3).

Only the standard library, so a second computer needs nothing extra to talk
to the API. Every request carries the worker token; heartbeat, upload and
finish also carry the attempt id and lease token from the claim.
"""

from __future__ import annotations

import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


class ApiError(RuntimeError):
    """The API answered with an error, or couldn't be reached."""

    def __init__(self, status: int | None, message: str):
        super().__init__(f"API {status or 'unreachable'}: {message}")
        self.status = status


class ApiConflict(ApiError):
    """409: this attempt is no longer the job's current one. Stop working on it."""

    def __init__(self, reason: str):
        super().__init__(409, reason)
        self.reason = reason


class ApiClient:
    def __init__(self, base_url: str, token: str, timeout_s: float = 60):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s

    def claim(self, engine_version: str) -> dict | None:
        status, body = self._request("POST", "/internal/worker/claim", {"engine_version": engine_version})
        return None if status == 204 else json.loads(body)

    def heartbeat(self, job: dict) -> dict:
        return self._json("POST", f"/internal/jobs/{job['job_id']}/heartbeat", _attempt(job))

    def inputs(self, job: dict) -> list[dict]:
        return self._json("GET", f"/internal/jobs/{job['job_id']}/inputs")

    def download(self, url_path: str, target: Path) -> None:
        """Stream a file to `target` (written under a temporary name first)."""
        request = self._build("GET", url_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._open(request) as response, tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            while chunk := response.read(1024 * 1024):
                tmp.write(chunk)
        os.replace(tmp.name, target)

    def upload(self, job: dict, name: str, path: Path, sha256: str) -> dict:
        query = urllib.parse.urlencode({"sha256": sha256})
        headers = {"Content-Type": "application/octet-stream",
                   "X-Attempt-Id": job["attempt_id"], "X-Lease-Token": job["lease_token"]}
        status, body = self._request("PUT", f"/internal/jobs/{job['job_id']}/artifacts/{name}?{query}",
                                     data=path.read_bytes(), headers=headers)
        return json.loads(body)

    def complete(self, job: dict, result: dict) -> str:
        return self._json("POST", f"/internal/jobs/{job['job_id']}/complete",
                          {**_attempt(job), "result": result})["status"]

    def fail(self, job: dict, error_code: str, error_message: str, retryable: bool = False) -> str:
        """Report a failure. Returns "failed", or "queued" when a retryable one will be tried again."""
        return self._json("POST", f"/internal/jobs/{job['job_id']}/fail",
                          {**_attempt(job), "error_code": error_code, "error_message": error_message,
                           "retryable": retryable})["status"]

    def _json(self, method: str, path: str, body: dict | None = None) -> Any:
        _, raw = self._request(method, path, body)
        return json.loads(raw)

    def _request(self, method: str, path: str, body: dict | None = None,
                 data: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        request = self._build(method, path, body, data, headers)
        with self._open(request) as response:
            return response.status, response.read()

    def _build(self, method, path, body=None, data=None, headers=None) -> urllib.request.Request:
        headers = {"Authorization": f"Bearer {self.token}", **(headers or {})}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        return urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)

    def _open(self, request):
        try:
            return urllib.request.urlopen(request, timeout=self.timeout_s)
        except urllib.error.HTTPError as error:
            detail = _detail(error.read())
            if error.code == 409:
                raise ApiConflict(detail.get("reason", str(detail)) if isinstance(detail, dict) else str(detail))
            raise ApiError(error.code, str(detail)) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            raise ApiError(None, str(error)) from None


def _attempt(job: dict) -> dict:
    return {"attempt_id": job["attempt_id"], "lease_token": job["lease_token"]}


def _detail(raw: bytes) -> Any:
    try:
        return json.loads(raw).get("detail", raw.decode(errors="replace"))
    except (ValueError, AttributeError):
        return raw.decode(errors="replace")
