"""Which workers are online and what they are doing, for the site (brief §11, §22).

    GET /api/workers   -> every active worker: online or not, the job it runs now, jobs done in the last hour

The distributed part of MOVA is invisible unless someone opens a terminal.
This lets the site show it: "2 работника на линия, единият смята C2 при
трафик 1,0". A worker counts as online when it called the API in the last
ONLINE_S seconds: an idle worker asks for a job every few seconds, a busy one
sends a heartbeat every 10 s.

Nothing secret is returned: no tokens, and another user's experiment id is
hidden (the job's scenario still shows, so the activity is visible).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import UserDep
from .db import get_session

ONLINE_S = 30

router = APIRouter(prefix="/api", tags=["web app"])
SessionDep = Annotated[Session, Depends(get_session)]


class CurrentJob(BaseModel):
    scenario_key: str  # A, B or C
    label: str  # e.g. "C2 · трафик 1 · seed 42" in a search, else the scenario key
    running_s: float
    experiment_id: UUID | None  # only when the user may see that experiment


class WorkerOut(BaseModel):
    name: str
    online: bool
    last_seen_s: float | None  # seconds since its last call; null when it never called
    engine_version: str | None
    jobs_last_hour: int  # attempts it finished successfully in the last hour
    current: CurrentJob | None


@router.get("/workers", response_model=list[WorkerOut])
def list_workers(user: UserDep, db: SessionDep):
    rows = db.execute(text("""
        SELECT w.id, w.name, w.engine_version,
               extract(epoch FROM now() - w.last_seen_at) AS last_seen_s,
               (SELECT count(*) FROM job_attempts a
                 WHERE a.worker_id = w.id AND a.outcome = 'succeeded'
                   AND a.finished_at > now() - interval '1 hour') AS jobs_last_hour,
               j.scenario_key, j.params->'search' AS search,
               extract(epoch FROM now() - j.claimed_at) AS running_s,
               e.id AS experiment_id, e.created_by
        FROM workers w
        LEFT JOIN jobs j ON j.worker_id = w.id AND j.status = 'running' AND j.lease_expires_at > now()
        LEFT JOIN experiments e ON e.id = j.experiment_id
        WHERE w.revoked_at IS NULL
        ORDER BY w.name, j.claimed_at DESC
    """)).all()
    db.commit()
    workers: dict[UUID, WorkerOut] = {}
    for r in rows:
        if r.id in workers:  # one job per worker; keep the newest if a stale row slips in
            continue
        current = None
        if r.scenario_key is not None:
            found = r.search or {}
            label = (f"{found['candidate']} · трафик {found['level']:g} · seed {found['seed']}"
                     if found else r.scenario_key)
            may_see = user.role == "admin" or r.created_by == user.id
            current = CurrentJob(scenario_key=r.scenario_key, label=label, running_s=float(r.running_s),
                                 experiment_id=r.experiment_id if may_see else None)
        last_seen = None if r.last_seen_s is None else float(r.last_seen_s)
        workers[r.id] = WorkerOut(
            name=r.name, online=last_seen is not None and last_seen <= ONLINE_S, last_seen_s=last_seen,
            engine_version=r.engine_version, jobs_last_hour=r.jobs_last_hour, current=current,
        )
    return list(workers.values())
