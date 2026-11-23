"""The job queue in PostgreSQL (brief §12.2–12.3).

Every operation is one short transaction; no lock is held while SUMO runs.

- claim: `FOR UPDATE SKIP LOCKED` picks the oldest queued job that no other
  claim is looking at, so two workers never get the same job. The job gets a
  new attempt_id, a random lease token and a lease that ends on the
  database's clock (not the worker's).
- heartbeat / complete / fail: a single UPDATE whose WHERE clause checks the
  job id, attempt id, token hash, state and lease together. If any of them
  doesn't match, nothing changes, so a late answer from an old attempt can't
  overwrite a newer one. The reason is then looked up to answer clearly.
- Repeating an accepted complete or fail with the same body is safe and
  returns the same answer (brief §12.3).

Recovery (#23):
- Every claim first sweeps jobs whose lease ran out (the worker died or lost
  the network): back to the queue, or failed with `lease_expired` once all
  `max_attempts` (3) were used. So a dead worker's job goes to another one.
- `fail(retryable=True)` is for temporary problems only (e.g. a full disk):
  the job goes back to the queue if attempts are left. Everything else fails
  at once, so an invalid network isn't run three times unchanged.
- job_attempts keeps every claim and how it ended.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import search


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


class QueueConflict(Exception):
    """The request doesn't belong to the job's current, live attempt. Nothing changed."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason  # stable code for the worker: not_current_attempt, lease_expired, ...


class JobNotFound(Exception):
    pass


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    experiment_id: UUID
    scenario_key: str
    params: dict[str, Any]
    attempt: int
    attempt_id: UUID
    lease_token: str  # given to the worker once; the database keeps only its hash
    lease_expires_at: datetime


_CLAIM = text("""
    UPDATE jobs SET
        status = 'running',
        attempts = attempts + 1,
        attempt_id = :attempt_id,
        lease_token_hash = :token_hash,
        lease_expires_at = now() + make_interval(secs => :lease_s),
        worker_id = :worker_id,
        claimed_at = now(),
        heartbeat_at = now(),
        updated_at = now()
    WHERE id = (
        SELECT id FROM jobs
        WHERE status = 'queued' AND attempts < max_attempts
        ORDER BY created_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, experiment_id, scenario_key, params, attempts, lease_expires_at
""")


def claim(session: Session, worker_id: UUID, lease_s: int) -> Claim | None:
    """Give the oldest free job to this worker, or None if nothing is queued."""
    sweep_expired(session)
    attempt_id, token = uuid4(), new_token()
    row = session.execute(_CLAIM, {
        "attempt_id": attempt_id, "token_hash": token_hash(token), "lease_s": lease_s, "worker_id": worker_id,
    }).one_or_none()
    if row is None:
        session.commit()
        return None
    session.execute(text("""
        INSERT INTO job_attempts (id, job_id, worker_id, number) VALUES (:a, :j, :w, :n)
    """), {"a": attempt_id, "j": row.id, "w": worker_id, "n": row.attempts})
    session.execute(
        text("UPDATE experiments SET status = 'running' WHERE id = :e AND status = 'queued'"),
        {"e": row.experiment_id},
    )
    session.commit()
    return Claim(row.id, row.experiment_id, row.scenario_key, row.params, row.attempts,
                 attempt_id, token, row.lease_expires_at)


def sweep_expired(session: Session) -> int:
    """Jobs whose lease ran out go back to the queue, or fail after their last attempt.

    Two claims sweeping at once can't both move a job: the UPDATE locks the
    row, and the second one finds it no longer 'running'. Returns how many
    jobs were moved. The caller commits.
    """
    rows = session.execute(text("""
        UPDATE jobs SET
            status = CASE WHEN attempts < max_attempts THEN 'queued' ELSE 'failed' END,
            error_code = CASE WHEN attempts < max_attempts THEN NULL ELSE 'lease_expired' END,
            error_message = CASE WHEN attempts < max_attempts THEN NULL
                ELSE 'no heartbeat from the worker within the lease, on all ' || attempts || ' attempts' END,
            finished_at = CASE WHEN attempts < max_attempts THEN NULL ELSE now() END,
            updated_at = now()
        WHERE status = 'running' AND lease_expires_at <= now()
        RETURNING attempt_id, experiment_id, status
    """)).all()
    for row in rows:
        _end_attempt(session, row.attempt_id, "lease_expired", None)
        if row.status == "failed":
            _update_experiment(session, row.experiment_id)
    return len(rows)


def cancel_experiment(session: Session, experiment_id: UUID) -> str:
    """Stop an experiment: no new claims, and running jobs are told at their next heartbeat.

    Queued and running jobs become 'cancelled'. A running job's worker gets
    `cancel: true` from heartbeat and stops SUMO; its late complete or fail
    is refused (job_cancelled). Cancelling twice is fine. A finished
    experiment can't be cancelled: QueueConflict.

    Lock order is the same as complete/fail and the sweep (jobs first, then
    the experiment row), so a cancel racing a worker can't deadlock.
    """
    status = session.execute(text("SELECT status FROM experiments WHERE id = :e"),
                             {"e": experiment_id}).scalar_one()
    if status in ("succeeded", "failed"):
        session.commit()
        raise QueueConflict(f"experiment_{status}")
    running = session.execute(text("""
        UPDATE jobs SET status = 'cancelled', finished_at = now(), updated_at = now()
        WHERE experiment_id = :e AND status = 'running'
        RETURNING attempt_id
    """), {"e": experiment_id}).scalars().all()
    for attempt_id in running:
        _end_attempt(session, attempt_id, "cancelled", None)
    session.execute(text("""
        UPDATE jobs SET status = 'cancelled', finished_at = now(), updated_at = now()
        WHERE experiment_id = :e AND status = 'queued'
    """), {"e": experiment_id})
    session.execute(text("""
        UPDATE experiments SET status = 'cancelled', finished_at = now()
        WHERE id = :e AND status NOT IN ('succeeded', 'failed', 'cancelled')
    """), {"e": experiment_id})
    session.commit()
    return "cancelled"


def _end_attempt(session: Session, attempt_id: UUID, outcome: str, error_code: str | None) -> None:
    session.execute(text("""
        UPDATE job_attempts SET outcome = :o, error_code = :c, finished_at = now()
        WHERE id = :a AND outcome = 'running'
    """), {"a": attempt_id, "o": outcome, "c": error_code})


# The checks every call from a worker must pass, in one WHERE clause.
_CURRENT_ATTEMPT = """
    id = :job_id AND attempt_id = :attempt_id AND lease_token_hash = :token_hash
    AND status = 'running' AND lease_expires_at > now()
"""


def check_current(session: Session, job_id: UUID, attempt_id: UUID, lease_token: str) -> None:
    """Raise QueueConflict unless this is the job's current attempt and its lease is live."""
    args = _args(job_id, attempt_id, lease_token)
    current = _current(session, args)
    session.commit()
    if not (current.attempt_matches and current.status == "running" and current.lease_live):
        raise QueueConflict(_why_not(current))


def running_job_params(session: Session, job_id: UUID, worker_id: UUID) -> dict:
    """The params of a job this worker is running now. Inputs are only for the job's own worker."""
    row = session.execute(text("SELECT status, worker_id, params FROM jobs WHERE id = :j"),
                          {"j": job_id}).one_or_none()
    session.commit()
    if row is None:
        raise JobNotFound(str(job_id))
    if row.worker_id != worker_id or row.status != "running":
        raise QueueConflict("not_your_running_job")
    return row.params


def heartbeat(session: Session, job_id: UUID, attempt_id: UUID, lease_token: str, lease_s: int) -> dict:
    """Extend the lease. Tells the worker to stop if the job was cancelled meanwhile."""
    args = _args(job_id, attempt_id, lease_token)
    row = session.execute(text(f"""
        UPDATE jobs SET lease_expires_at = now() + make_interval(secs => :lease_s),
                        heartbeat_at = now(), updated_at = now()
        WHERE {_CURRENT_ATTEMPT}
        RETURNING lease_expires_at
    """), {**args, "lease_s": lease_s}).one_or_none()
    if row is not None:
        session.commit()
        return {"cancel": False, "lease_expires_at": row.lease_expires_at}
    current = _current(session, args)
    session.commit()
    if current.status == "cancelled":  # brief §12.3: the worker learns it at heartbeat
        return {"cancel": True, "lease_expires_at": None}
    raise QueueConflict(_why_not(current))


def complete(session: Session, job_id: UUID, attempt_id: UUID, lease_token: str, result: dict) -> str:
    """Accept the result of the current attempt. Returns the job's status."""
    return _finish(session, _args(job_id, attempt_id, lease_token), "succeeded", {"result": result})


def fail(session: Session, job_id: UUID, attempt_id: UUID, lease_token: str,
         error_code: str, error_message: str | None, retryable: bool = False) -> str:
    """Record that the current attempt failed, and why.

    Returns the job's status: "failed", or "queued" when the failure is
    temporary (`retryable`) and attempts are left, so another try follows.
    """
    return _finish(session, _args(job_id, attempt_id, lease_token), "failed",
                   {"error_code": error_code, "error_message": error_message}, retryable)


def _finish(session: Session, args: dict, status: str, fields: dict, retryable: bool = False) -> str:
    values = {"result": None, "error_code": None, "error_message": None, **fields}
    row = session.execute(text(f"""
        UPDATE jobs SET
            status = CASE WHEN :retry AND attempts < max_attempts THEN 'queued' ELSE :status END,
            result = CAST(:result AS jsonb),
            -- Back in the queue, the job is only waiting: the reason stays in job_attempts.
            error_code = CASE WHEN :retry AND attempts < max_attempts THEN NULL ELSE :error_code END,
            error_message = CASE WHEN :retry AND attempts < max_attempts THEN NULL ELSE :error_message END,
            finished_at = CASE WHEN :retry AND attempts < max_attempts THEN NULL ELSE now() END,
            updated_at = now()
        WHERE {_CURRENT_ATTEMPT}
        RETURNING experiment_id, status
    """), {**args, "status": status, "retry": retryable, **values,
           "result": _json(values["result"])}).one_or_none()
    if row is not None:
        _end_attempt(session, args["attempt_id"], status, values["error_code"])
        if row.status != "queued":
            _update_experiment(session, row.experiment_id)
        session.commit()
        return row.status

    current = _current(session, args)
    session.commit()
    # The same finish sent again (e.g. the reply was lost): same answer, no change.
    if retryable and current.status == "queued" and current.attempt_matches:
        return current.status  # requeued by this attempt: its error is in job_attempts, not on the job
    if (current.status == status and current.attempt_matches
            and current.result == values["result"] and current.error_code == values["error_code"]):
        return current.status
    raise QueueConflict(_why_not(current))


def _update_experiment(session: Session, experiment_id: UUID) -> None:
    """Finish the experiment when its last job finishes.

    The experiment row is locked first, so when two workers finish its last
    two jobs at the same moment, the second one waits and then sees both.
    """
    session.execute(text("SELECT id FROM experiments WHERE id = :e FOR UPDATE"), {"e": experiment_id})
    if search.advance(session, experiment_id):  # Find variants moves between stages instead
        return
    counts = dict(session.execute(
        text("SELECT status, count(*) FROM jobs WHERE experiment_id = :e GROUP BY status"),
        {"e": experiment_id},
    ).all())
    if counts.get("queued") or counts.get("running"):
        return
    if counts.get("failed"):
        status = "failed"
    elif counts.get("cancelled"):
        status = "cancelled"
    else:
        status = "succeeded"
    session.execute(text("""
        UPDATE experiments SET status = :s, finished_at = now()
        WHERE id = :e AND status NOT IN ('succeeded', 'failed', 'cancelled')
    """), {"s": status, "e": experiment_id})


@dataclass(frozen=True)
class _Current:
    status: str
    attempt_matches: bool
    lease_live: bool
    result: dict | None
    error_code: str | None


def _current(session: Session, args: dict) -> _Current:
    row = session.execute(text("""
        SELECT status, attempt_id = :attempt_id AND lease_token_hash = :token_hash AS attempt_matches,
               coalesce(lease_expires_at > now(), false) AS lease_live, result, error_code
        FROM jobs WHERE id = :job_id
    """), args).one_or_none()
    if row is None:
        raise JobNotFound(str(args["job_id"]))
    return _Current(row.status, bool(row.attempt_matches), row.lease_live, row.result, row.error_code)


def _why_not(current: _Current) -> str:
    if not current.attempt_matches:
        return "not_current_attempt"  # an older attempt, or a wrong token
    if current.status == "queued":
        return "attempt_ended"  # its lease ran out or it failed; the job waits for a new attempt
    if current.status != "running":
        return f"job_{current.status}"
    return "lease_expired"


def _args(job_id: UUID, attempt_id: UUID, lease_token: str) -> dict:
    return {"job_id": job_id, "attempt_id": attempt_id, "token_hash": token_hash(lease_token)}


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)
