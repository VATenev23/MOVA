"""Endpoints for workers (brief §13.3). Every call needs a worker token.

    POST /internal/worker/claim           -> 200 with a job, or 204 when nothing is queued
    POST /internal/jobs/{id}/heartbeat    -> 200 {cancel, lease_expires_at}
    POST /internal/jobs/{id}/complete     -> 200 {status: "succeeded"}
    POST /internal/jobs/{id}/fail         -> 200 {status: "failed"}

A request that isn't from the job's current, live attempt gets 409 with a
reason code and changes nothing. Inputs and artifact upload come with the
worker (#15).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import queue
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


@router.post("/jobs/{job_id}/complete", response_model=FinishResponse)
def complete(job_id: UUID, body: CompleteRequest, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        return {"status": queue.complete(session, job_id, body.attempt_id, body.lease_token, body.result)}


@router.post("/jobs/{job_id}/fail", response_model=FinishResponse)
def fail(job_id: UUID, body: FailRequest, worker_id: WorkerDep, session: SessionDep):
    with _queue_errors():
        return {"status": queue.fail(session, job_id, body.attempt_id, body.lease_token,
                                     body.error_code, body.error_message)}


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
