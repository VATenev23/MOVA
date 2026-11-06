"""Endpoints for workers (brief §13.3). Every call needs a worker token.

    POST /internal/worker/claim                 -> 200 with a job, or 204 when nothing is queued
    POST /internal/jobs/{id}/heartbeat          -> 200 {cancel, lease_expires_at}
    GET  /internal/jobs/{id}/inputs             -> the job's input files with their SHA-256
    GET  /internal/jobs/{id}/inputs/{sha256}    -> one of those files
    PUT  /internal/jobs/{id}/artifacts/{name}   -> store one result file (hash checked)
    POST /internal/jobs/{id}/complete           -> 200 {status: "succeeded"}
    POST /internal/jobs/{id}/fail               -> 200 {status: "failed"}, or "queued" if retryable

A request that isn't from the job's current, live attempt gets 409 with a
reason code and changes nothing. A worker can download only the files its
own running job lists (brief §12.4): no paths, no URLs from users.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import queue, storage
from .config import get_settings
from .db import get_session

router = APIRouter(prefix="/internal", tags=["workers"])

SessionDep = Annotated[Session, Depends(get_session)]


def current_worker(session: SessionDep, authorization: Annotated[str | None, Header()] = None) -> UUID:
    """The worker behind `Authorization: Bearer <token>`. Revoked tokens are refused."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "worker token required",
                            headers={"WWW-Authenticate": "Bearer"})
    worker_id = session.execute(text("""
        UPDATE workers SET last_seen_at = now()
        WHERE token_hash = :h AND revoked_at IS NULL
        RETURNING id
    """), {"h": queue.token_hash(token)}).scalar_one_or_none()
    session.commit()
    if worker_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown or revoked worker token",
                            headers={"WWW-Authenticate": "Bearer"})
    return worker_id


WorkerDep = Annotated[UUID, Depends(current_worker)]


class ClaimRequest(BaseModel):
    engine_version: str | None = Field(None, max_length=200, examples=["Eclipse SUMO sumo 1.28.0"])


class ClaimResponse(BaseModel):
    job_id: UUID
    experiment_id: UUID
    scenario_key: str
    params: dict[str, Any]
    attempt: int
    attempt_id: UUID
    lease_token: str
    lease_expires_at: datetime
    heartbeat_s: int


class AttemptRequest(BaseModel):
    attempt_id: UUID
    lease_token: str = Field(min_length=1, max_length=200)


class HeartbeatResponse(BaseModel):
    cancel: bool  # true: the job was cancelled, stop SUMO and don't report
    lease_expires_at: datetime | None


class CompleteRequest(AttemptRequest):
    result: dict[str, Any]


class FailRequest(AttemptRequest):
    error_code: str = Field(min_length=1, max_length=64, examples=["sumo_exit_1", "invalid_network"])
    error_message: str | None = Field(None, max_length=4000)
    # True only for temporary problems (e.g. disk full): the job is tried again
    # if attempts are left. A bad network or a SUMO error is never retried.
    retryable: bool = False


class FinishResponse(BaseModel):
    status: str


@router.post("/worker/claim", response_model=ClaimResponse,
             responses={204: {"description": "Nothing is queued; ask again later."}})
def claim(body: ClaimRequest, worker_id: WorkerDep, session: SessionDep):
    if body.engine_version:
        session.execute(text("UPDATE workers SET engine_version = :v WHERE id = :w"),
                        {"v": body.engine_version, "w": worker_id})
    settings = get_settings()
    job = queue.claim(session, worker_id, settings.lease_seconds)
    if job is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return ClaimResponse(
        job_id=job.job_id, experiment_id=job.experiment_id, scenario_key=job.scenario_key,
        params=job.params, attempt=job.attempt, attempt_id=job.attempt_id, lease_token=job.lease_token,
        lease_expires_at=job.lease_expires_at, heartbeat_s=settings.heartbeat_seconds,
    )


@router.post("/jobs/{job_id}/heartbeat", response_model=HeartbeatResponse)
def heartbeat(job_id: UUID, body: AttemptRequest, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        return queue.heartbeat(session, job_id, body.attempt_id, body.lease_token, get_settings().lease_seconds)


class InputFile(BaseModel):
    role: str  # "net", "trips", "catalog"
    name: str  # the file name SUMO expects, e.g. "base.net.xml"
    sha256: str
    size: int
    url: str


@router.get("/jobs/{job_id}/inputs", response_model=list[InputFile])
def inputs(job_id: UUID, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        params = queue.running_job_params(session, job_id, worker_id)
    files = []
    for item in params.get("inputs", []):
        path = storage.input_path(item["sha256"])
        if not path.exists():
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"input {item['name']} is missing on the API")
        files.append(InputFile(**item, size=path.stat().st_size,
                               url=f"/internal/jobs/{job_id}/inputs/{item['sha256']}"))
    return files


@router.get("/jobs/{job_id}/inputs/{sha256}", response_class=FileResponse)
def input_file(job_id: UUID, sha256: str, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        params = queue.running_job_params(session, job_id, worker_id)
    if sha256 not in {item["sha256"] for item in params.get("inputs", [])}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not an input of this job")
    return FileResponse(storage.input_path(sha256), media_type="application/octet-stream")


@router.put("/jobs/{job_id}/artifacts/{name}")
def upload_artifact(
    job_id: UUID,
    name: str,
    worker_id: WorkerDep,
    session: SessionDep,
    content: Annotated[bytes, Body(media_type="application/octet-stream")],
    sha256: Annotated[str, Query(pattern="^[0-9a-f]{64}$")],
    x_attempt_id: Annotated[UUID, Header()],
    x_lease_token: Annotated[str, Header()],
):
    """One result file of the current attempt. Stored only if its SHA-256 matches."""
    with _queue_errors():
        queue.check_current(session, job_id, x_attempt_id, x_lease_token)
    try:
        size = storage.save_artifact(x_attempt_id, name, io.BytesIO(content), sha256,
                                     get_settings().max_artifact_bytes)
    except storage.StorageError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    return {"name": name, "sha256": sha256, "size": size}


@router.post("/jobs/{job_id}/complete", response_model=FinishResponse)
def complete(job_id: UUID, body: CompleteRequest, worker_id: WorkerDep, session: SessionDep):
    # Files first, then the final result (brief §12.4): every artifact the
    # result lists must already be stored with the same size and hash.
    problems = [p for a in body.result.get("artifacts", [])
                if (p := storage.artifact_problem(body.attempt_id, a)) is not None]
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {"artifacts": problems})
    with _queue_errors():
        return {"status": queue.complete(session, job_id, body.attempt_id, body.lease_token, body.result)}


@router.post("/jobs/{job_id}/fail", response_model=FinishResponse)
def fail(job_id: UUID, body: FailRequest, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        return {"status": queue.fail(session, job_id, body.attempt_id, body.lease_token,
                                     body.error_code, body.error_message, body.retryable)}


class _queue_errors:
    """Turn queue exceptions into HTTP answers: 404 unknown job, 409 not the current attempt."""

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if isinstance(error, queue.JobNotFound):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such job") from error
        if isinstance(error, queue.QueueConflict):
            raise HTTPException(status.HTTP_409_CONFLICT, {"reason": error.reason}) from error
        return False
