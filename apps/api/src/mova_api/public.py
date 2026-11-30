"""Endpoints for the web app (brief §13.2). Every one needs a logged-in user.

    GET  /api/regions                          -> the regions that can be run
    GET  /api/regions/{slug}/network           -> street lines (GeoJSON) for the map
    GET  /api/regions/{slug}/interventions     -> the catalog: what can be picked, and which pairs
    POST /api/scenarios                        -> 201 the closure + the picked interventions
    GET  /api/scenarios/{id}
    POST /api/experiments                      -> 202 {id}: a job per scenario (A, B, and C if picked)
    POST /api/experiments/{id}/cancel          -> stop a run: queued jobs won't start, running ones stop
    GET  /api/experiments                      -> the user's latest experiments
    GET  /api/experiments/{id}                 -> status and each job's progress (poll this)
    GET  /api/experiments/{id}/comparison      -> the comparison document, once every job succeeded
    POST   /api/experiments/{id}/share         -> 201 {token, path, expires_at}: a read-only link
    DELETE /api/experiments/{id}/share         -> 204, every link to it stops working
    GET  /api/shared/{token}                   -> no login: that one comparison, read-only

POST needs the X-CSRF-Token header (auth.py). Starting an experiment only
writes rows: workers do the running (brief §13.2). A user sees only their
own scenarios and experiments; an admin sees all. Someone else's id answers
404, the same as an id that doesn't exist, so ids can't be probed.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import comparison, queue, regions, search, storage
from .auth import ChangingUserDep, CurrentUser, UserDep
from .config import get_settings
from .db import get_session

router = APIRouter(prefix="/api", tags=["web app"])
# The one place without a login: a share link's token is its own permission.
shared_router = APIRouter(prefix="/api", tags=["shared"])
SessionDep = Annotated[Session, Depends(get_session)]

NOT_FOUND = "няма такъв запис"


# --- regions ---

class RegionOut(BaseModel):
    slug: str
    name: str
    bbox: dict[str, float]
    data_level: str
    closure: dict[str, Any]  # street, osm_way, closed_edges
    # Bus lines are available (decision 0005): the site shows „С автобуси“ only then.
    has_transit: bool = False
    transit_lines: list[dict[str, str]] = []  # id, line, direction


@router.get("/regions", response_model=list[RegionOut])
def list_regions(user: UserDep, db: SessionDep):
    rows = db.execute(text("SELECT slug, name, bbox, data_level, config FROM regions "
                           "WHERE config ? 'inputs' ORDER BY name")).all()
    return [RegionOut(slug=r.slug, name=r.name, bbox=r.bbox, data_level=r.data_level,
                      closure=r.config["closure"], has_transit="transit" in r.config,
                      transit_lines=r.config.get("transit", {}).get("lines", [])) for r in rows]


@router.get("/regions/{slug}/network", response_class=FileResponse)
def region_network(slug: str, user: UserDep, db: SessionDep):
    region = _region(db, slug)
    return FileResponse(storage.input_path(region.config["streets_sha256"]), media_type="application/geo+json")


class InterventionOut(BaseModel):
    code: str  # what POST /api/scenarios takes, e.g. "C1a"
    id: str
    variant: str | None
    label: str
    kind: str
    changes_routes: bool  # false: routes are fixed before the run, so the effect may be understated
    where: str | None


class ExcludedPair(BaseModel):
    items: list[str]
    reason: str


class CatalogOut(BaseModel):
    items: list[InterventionOut]
    pairs: list[list[str]]  # the only combinations allowed besides single items
    excluded_pairs: list[ExcludedPair]
    not_built_yet: dict[str, str]


@router.get("/regions/{slug}/interventions", response_model=CatalogOut)
def region_interventions(slug: str, user: UserDep, db: SessionDep):
    catalog = _region(db, slug).config["catalog"]
    return CatalogOut(
        items=list(regions.catalog_codes(catalog).values()),
        pairs=catalog.get("pairs", []),
        excluded_pairs=[{"items": p["items"], "reason": p["reason"]} for p in catalog.get("excluded_pairs", [])],
        not_built_yet=catalog.get("not_built_yet", {}),
    )


def _region(db: Session, slug: str):
    region = regions.load(db, slug)
    if region is None or "inputs" not in region.config:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return region


# --- scenarios ---

class ScenarioIn(BaseModel):
    region: str = Field(min_length=1, max_length=64, examples=["meden-rudnik"])
    name: str | None = Field(None, max_length=200)
    interventions: list[str] = Field(default_factory=list, max_length=2, examples=[["C1a", "C3"]])


class ScenarioOut(BaseModel):
    id: UUID
    region: str
    name: str
    closed_osm_way: int
    interventions: list[str]  # codes, e.g. ["C1a", "C3"]; empty means only the closure
    created_at: datetime


@router.post("/scenarios", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED)
def create_scenario(body: ScenarioIn, user: ChangingUserDep, db: SessionDep):
    region = _region(db, body.region)
    catalog = region.config["catalog"]
    try:
        codes = regions.check_choice(catalog, body.interventions)
    except regions.CatalogError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    known = regions.catalog_codes(catalog)
    closure = region.config["closure"]
    name = body.name or " + ".join([f"{closure['street']} затворена", *codes])
    row = db.execute(text("""
        INSERT INTO scenarios (region_id, owner_id, name, closed_osm_way, interventions)
        VALUES (:r, :u, :n, :w, CAST(:i AS jsonb))
        RETURNING id, name, closed_osm_way, created_at
    """), {"r": region.id, "u": user.id, "n": name, "w": closure["osm_way"],
           "i": json.dumps([{"id": known[c]["id"], "variant": known[c]["variant"]} for c in codes])}).one()
    db.commit()
    return ScenarioOut(id=row.id, region=region.slug, name=row.name, closed_osm_way=row.closed_osm_way,
                       interventions=codes, created_at=row.created_at)


@router.get("/scenarios/{scenario_id}", response_model=ScenarioOut)
def get_scenario(scenario_id: UUID, user: UserDep, db: SessionDep):
    row = _scenario(db, scenario_id, user)
    return ScenarioOut(id=row.id, region=row.slug, name=row.name, closed_osm_way=row.closed_osm_way,
                       interventions=_codes(row.interventions), created_at=row.created_at)


def _scenario(db: Session, scenario_id: UUID, user: CurrentUser):
    row = db.execute(text("""
        SELECT s.id, s.owner_id, s.name, s.closed_osm_way, s.interventions, s.created_at, r.slug
        FROM scenarios s JOIN regions r ON r.id = s.region_id WHERE s.id = :s
    """), {"s": scenario_id}).one_or_none()
    if row is None or not _may_see(user, row.owner_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return row


def _codes(interventions: list[dict]) -> list[str]:
    return [i["id"] + (i.get("variant") or "") for i in interventions]


def _sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _may_see(user: CurrentUser, owner_id: UUID) -> bool:
    return user.role == "admin" or owner_id == user.id


# --- experiments ---

class ExperimentIn(BaseModel):
    scenario_id: UUID
    # compare: A, B and the scenario's C. find_variants: search the catalog around the closure (search.py).
    kind: Literal["compare", "find_variants"] = "compare"
    # Run the region's bus lines with the cars (decision 0005). Off by default: then
    # the jobs are exactly what they were before buses existed.
    with_buses: bool = False


class JobOut(BaseModel):
    key: str  # A, B or C
    label: str
    status: str  # queued, running, succeeded, failed, cancelled
    attempts: int
    error_code: str | None
    error_message: str | None
    # Find variants only: which candidate, traffic level, seed and stage this run is.
    candidate: str | None = None
    level: float | None = None
    seed: int | None = None
    stage: int | None = None
    # The worker of the current or last attempt, e.g. "valeri-laptop": which machine ran it.
    worker: str | None = None


class ExperimentOut(BaseModel):
    id: UUID
    kind: str  # compare or find_variants
    scenario_id: UUID
    scenario_name: str
    region: str
    status: str
    done: int  # jobs that finished, any way
    total: int
    jobs: list[JobOut]
    stage: int | None = None  # Find variants: 1 while the candidates run, 2 while the finalists are rerun
    with_buses: bool = False  # ran with the region's bus lines (decision 0005)
    created_at: datetime
    finished_at: datetime | None


@router.post("/experiments", response_model=ExperimentOut, status_code=status.HTTP_202_ACCEPTED)
def create_experiment(body: ExperimentIn, user: ChangingUserDep, db: SessionDep):
    """Plan the runs and queue them. Returns at once; poll GET /api/experiments/{id}."""
    scenario = _scenario(db, body.scenario_id, user)
    region = _region(db, scenario.slug)
    config = _with_buses(region.config) if body.with_buses else region.config
    closure = config["closure"]
    codes = _codes(scenario.interventions)
    if body.kind == search.KIND:
        return _start_search(db, scenario, region, codes, user, config)
    specs = [
        {"key": "A", "label": "без промяна"},
        {"key": "B", "label": f"{closure['street']} затворена", "closed_edges": closure["closed_edges"]},
    ]
    if codes:
        specs.append({"key": "C", "label": " + ".join([f"{closure['street']} затворена", *codes]),
                      "closed_edges": closure["closed_edges"], "interventions": codes})
    # Frozen now: re-registering the region later doesn't change what this experiment ran.
    plan = {"region": region.slug, "settings": config["simulation"], "inputs": config["inputs"], "scenarios": specs}

    experiment_id = db.execute(text("""
        INSERT INTO experiments (scenario_id, created_by, kind, plan)
        VALUES (:s, :u, 'compare', CAST(:p AS jsonb)) RETURNING id
    """), {"s": scenario.id, "u": user.id, "p": json.dumps(plan, ensure_ascii=False)}).scalar_one()
    for i, spec in enumerate(specs):
        params = {"region": region.slug, "scenario": spec, "settings": config["simulation"],
                  "inputs": config["inputs"]}
        # created_at a microsecond apart: workers take the oldest first, so A starts first.
        db.execute(text("""
            INSERT INTO jobs (experiment_id, scenario_key, params, created_at)
            VALUES (:e, :k, CAST(:p AS jsonb), clock_timestamp() + make_interval(secs => :i * 0.000001))
        """), {"e": experiment_id, "k": spec["key"], "p": json.dumps(params, ensure_ascii=False), "i": i})
    db.commit()
    return _experiment(db, experiment_id, user)


def _with_buses(config: dict) -> dict:
    """The region's config with the bus lines added to every job's inputs and settings."""
    if "transit" not in config:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "районът няма данни за автобусите")
    return {**config, "inputs": [*config["inputs"], config["transit"]["input"]],
            "simulation": {**config["simulation"], "transit": True}}


def _start_search(db: Session, scenario, region, codes: list[str], user: CurrentUser,
                  config: dict) -> ExperimentOut:
    """Stage 1 of „Намери варианти“: A, B and every candidate at each traffic level (search.py)."""
    if codes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "търсенето започва само от затварянето: изберете „Само затварянето“")
    # Frozen now, like a comparison: re-registering the region later doesn't change this search.
    plan = {"region": region.slug, "simulation": config["simulation"], "inputs": config["inputs"],
            "closure": config["closure"], "search": search.plan(config)}
    experiment_id = db.execute(text("""
        INSERT INTO experiments (scenario_id, created_by, kind, plan)
        VALUES (:s, :u, :k, CAST(:p AS jsonb)) RETURNING id
    """), {"s": scenario.id, "u": user.id, "k": search.KIND,
           "p": json.dumps(plan, ensure_ascii=False)}).scalar_one()
    search.insert_jobs(db, experiment_id, search.stage1_jobs(plan, plan["search"]))
    db.commit()
    return _experiment(db, experiment_id, user)


@router.get("/experiments", response_model=list[ExperimentOut])
def list_experiments(user: UserDep, db: SessionDep):
    ids = db.execute(text("""
        SELECT id FROM experiments WHERE created_by = :u OR :admin ORDER BY created_at DESC LIMIT 20
    """), {"u": user.id, "admin": user.role == "admin"}).scalars().all()
    return [_experiment(db, i, user) for i in ids]


@router.get("/experiments/{experiment_id}", response_model=ExperimentOut)
def get_experiment(experiment_id: UUID, user: UserDep, db: SessionDep):
    return _experiment(db, experiment_id, user)


@router.get("/experiments/{experiment_id}/comparison",
            responses={409: {"description": "Not finished yet, or a job failed."}})
def get_comparison(experiment_id: UUID, user: UserDep, db: SessionDep, response: Response):
    experiment = _experiment(db, experiment_id, user)
    if experiment.kind == search.KIND:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "status": experiment.status,
            "message": "това е търсене на варианти: сравнението е за всеки финалист поотделно"})
    if experiment.status != "succeeded":
        detail = {"status": experiment.status,
                  "message": "сравнението още не е готово" if experiment.status in ("queued", "running")
                  else "някое от пусканията не завърши успешно, затова няма сравнение"}
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    response.headers["Cache-Control"] = "private, max-age=3600"  # a finished comparison never changes
    return _comparison_document(db, experiment_id, experiment.region)


def _comparison_document(db: Session, experiment_id: UUID, region_slug: str,
                         results: dict[str, dict] | None = None) -> dict[str, Any]:
    """The comparison of a succeeded experiment, checked against the contract's rules."""
    row = db.execute(text("SELECT finished_at FROM experiments WHERE id = :e"), {"e": experiment_id}).one()
    if results is None:
        results = dict(db.execute(text("SELECT scenario_key, result FROM jobs WHERE experiment_id = :e"),
                                  {"e": experiment_id}).all())
    region = _region(db, region_slug)
    try:
        return comparison.build(experiment_id=str(experiment_id), finished_at=row.finished_at,
                                region=region, results=results)
    except comparison.ComparisonProblem as error:
        # Never show numbers that break the contract's rules (AGENTS.md, data honesty).
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            {"message": "резултатите не могат да се сравнят честно", "problems": error.problems})


# --- Find variants (brief §9, search.py) ---

@router.get("/experiments/{experiment_id}/variants",
            responses={409: {"description": "Not a search, or not finished yet."}})
def get_variants(experiment_id: UUID, user: UserDep, db: SessionDep, response: Response):
    """The finished search in the shape of packages/contracts/variants.schema.json."""
    experiment = _search(db, experiment_id, user)
    document = _variants_document(db, experiment_id, experiment.region)
    response.headers["Cache-Control"] = "private, max-age=3600"
    return document


@router.get("/experiments/{experiment_id}/variants/{name}/comparison",
            responses={404: {"description": "Not a finalist of this search."}})
def get_variant_comparison(experiment_id: UUID, name: str, user: UserDep, db: SessionDep, response: Response):
    """A, B and one finalist at the assumed traffic, as a normal comparison: the finalist's map."""
    experiment = _search(db, experiment_id, user)
    finalist_names = {f["name"] for f in _variants_document(db, experiment_id, experiment.region)["finalists"]}
    if name not in finalist_names:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "това не е финалист на търсенето")
    results = search.finalist_results(db, experiment_id, name)
    if set(results) != {"A", "B", "C"}:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "липсва успешно пускане на A, B или финалиста при допуснатия трафик")
    response.headers["Cache-Control"] = "private, max-age=3600"
    return _comparison_document(db, experiment_id, experiment.region, results)


def _search(db: Session, experiment_id: UUID, user: CurrentUser) -> ExperimentOut:
    experiment = _experiment(db, experiment_id, user)
    if experiment.kind != search.KIND:
        raise HTTPException(status.HTTP_409_CONFLICT, "това пускане не е търсене на варианти")
    if experiment.status != "succeeded":
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "status": experiment.status,
            "message": "търсенето още не е завършило" if experiment.status in ("queued", "running")
            else "търсенето не завърши"})
    return experiment


def _variants_document(db: Session, experiment_id: UUID, region_slug: str) -> dict[str, Any]:
    try:
        return search.document(db, experiment_id, _region(db, region_slug))
    except search.SearchProblem as error:
        # Same honesty rule as the comparison: a result that breaks the contract is never shown.
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            {"message": "резултатът от търсенето нарушава правилата", "problems": error.problems})


# --- read-only share links (brief §10.5) ---

class ShareOut(BaseModel):
    token: str  # shown once: only its SHA-256 is stored
    path: str  # where the web app shows it, e.g. "/shared/<token>"
    expires_at: datetime


class SharedExperiment(BaseModel):
    scenario_name: str
    region: str
    interventions: list[str]
    finished_at: datetime | None
    expires_at: datetime


class SharedOut(BaseModel):
    experiment: SharedExperiment
    comparison: dict[str, Any]


@router.post("/experiments/{experiment_id}/cancel", response_model=ExperimentOut,
             responses={409: {"description": "The run already finished."}})
def cancel_experiment(experiment_id: UUID, user: ChangingUserDep, db: SessionDep):
    """Stop a run (brief §12.3): queued jobs won't start, running ones stop at their next heartbeat."""
    _experiment(db, experiment_id, user)  # 404 for someone else's run, like every other endpoint
    try:
        queue.cancel_experiment(db, experiment_id)
    except queue.QueueConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            {"reason": error.reason, "message": "пускането вече е завършило"}) from error
    return _experiment(db, experiment_id, user)


@router.post("/experiments/{experiment_id}/share", response_model=ShareOut,
             status_code=status.HTTP_201_CREATED,
             responses={409: {"description": "Only a finished, successful experiment can be shared."}})
def share_experiment(experiment_id: UUID, user: ChangingUserDep, db: SessionDep):
    """A new read-only link. Anyone who has it sees this one comparison, without logging in."""
    experiment = _experiment(db, experiment_id, user)
    if experiment.status != "succeeded":
        raise HTTPException(status.HTTP_409_CONFLICT, "може да се сподели само завършено успешно пускане")
    token = secrets.token_urlsafe(24)
    expires_at = db.execute(text("""
        INSERT INTO share_links (experiment_id, created_by, token_hash, expires_at)
        VALUES (:e, :u, :h, now() + make_interval(days => :d)) RETURNING expires_at
    """), {"e": experiment_id, "u": user.id, "h": _sha256(token), "d": get_settings().share_days}).scalar_one()
    db.commit()
    return ShareOut(token=token, path=f"/shared/{token}", expires_at=expires_at)


@router.delete("/experiments/{experiment_id}/share", status_code=status.HTTP_204_NO_CONTENT)
def revoke_shares(experiment_id: UUID, user: ChangingUserDep, db: SessionDep):
    """Stop every link to this experiment at once."""
    _experiment(db, experiment_id, user)
    db.execute(text("UPDATE share_links SET revoked_at = now() WHERE experiment_id = :e AND revoked_at IS NULL"),
               {"e": experiment_id})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@shared_router.get("/shared/{token}", response_model=SharedOut)
def shared_comparison(token: str, db: SessionDep, response: Response):
    """No login: the token is the permission. Unknown, expired and revoked links all answer 404."""
    row = db.execute(text("""
        SELECT e.id, e.status, e.finished_at, l.expires_at, s.name, s.interventions, r.slug
        FROM share_links l
        JOIN experiments e ON e.id = l.experiment_id
        JOIN scenarios s ON s.id = e.scenario_id
        JOIN regions r ON r.id = s.region_id
        WHERE l.token_hash = :h AND l.revoked_at IS NULL AND l.expires_at > now()
    """), {"h": _sha256(token)}).one_or_none()
    if row is None or row.status != "succeeded":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "линкът не съществува, изтекъл е или е спрян")
    document = _comparison_document(db, row.id, row.slug)
    response.headers["Cache-Control"] = "no-store"  # a revoked link must stop working at once
    response.headers["Referrer-Policy"] = "no-referrer"  # don't leak the token to linked sites
    return SharedOut(
        experiment=SharedExperiment(scenario_name=row.name, region=row.slug,
                                    interventions=_codes(row.interventions),
                                    finished_at=row.finished_at, expires_at=row.expires_at),
        comparison=document,
    )


def _experiment(db: Session, experiment_id: UUID, user: CurrentUser) -> ExperimentOut:
    # A dead worker's job goes back to the queue here too, not only when another
    # worker claims: with no worker left, the site then says "чака работник"
    # instead of "изчислява се" forever. Committed below.
    queue.sweep_expired(db)
    row = db.execute(text("""
        SELECT e.id, e.created_by, e.kind, e.status, e.plan, e.created_at, e.finished_at,
               s.id AS scenario_id, s.name AS scenario_name, r.slug
        FROM experiments e JOIN scenarios s ON s.id = e.scenario_id JOIN regions r ON r.id = s.region_id
        WHERE e.id = :e
    """), {"e": experiment_id}).one_or_none()
    if row is None or not _may_see(user, row.created_by):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    labels = {s["key"]: s["label"] for s in row.plan.get("scenarios", [])}
    jobs = []
    for j in db.execute(text("""
        SELECT j.scenario_key, j.status, j.attempts, j.error_code, j.error_message,
               j.params->'search' AS search, w.name AS worker
        FROM jobs j LEFT JOIN workers w ON w.id = j.worker_id
        WHERE j.experiment_id = :e ORDER BY j.created_at
    """), {"e": experiment_id}):
        found = j.search or {}
        label = (f"{found['candidate']} · трафик {found['level']:g} · seed {found['seed']}" if found
                 else labels.get(j.scenario_key, j.scenario_key))
        jobs.append(JobOut(key=j.scenario_key, label=label, status=j.status, attempts=j.attempts,
                           error_code=j.error_code, error_message=j.error_message,
                           candidate=found.get("candidate"), level=found.get("level"),
                           seed=found.get("seed"), stage=found.get("stage"), worker=j.worker))
    if row.kind != search.KIND:
        jobs.sort(key=lambda j: j.key)
    db.commit()
    return ExperimentOut(
        id=row.id, kind=row.kind, scenario_id=row.scenario_id, scenario_name=row.scenario_name,
        region=row.slug, status=row.status,
        done=sum(j.status in ("succeeded", "failed", "cancelled") for j in jobs),
        total=len(jobs), jobs=jobs, stage=max((j.stage for j in jobs if j.stage), default=None),
        # A comparison keeps its settings under "settings", a search under "simulation".
        with_buses=bool((row.plan.get("settings") or row.plan.get("simulation") or {}).get("transit")),
        created_at=row.created_at, finished_at=row.finished_at,
    )
