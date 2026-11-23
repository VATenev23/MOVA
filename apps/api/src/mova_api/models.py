"""Database tables (brief §13.1). Ids are UUIDs, timestamps are UTC.

Statuses are plain text with CHECK constraints instead of PostgreSQL enums,
so adding a state later is one migration line. The schema itself only
changes through Alembic migrations in migrations/versions/.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")  # brief §12.3


class Base(DeclarativeBase):
    # Predictable constraint names, so migrations can refer to them.
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
    })


def _id() -> Mapped[UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


ROLES = ("planner", "admin")  # brief §14: планировчик, администратор


class User(Base):
    """An account. No public sign-up (brief §14): accounts come from `python -m mova_api.users add`."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="role_known"),)

    id: Mapped[UUID] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(Text)  # argon2id, never the password
    role: Mapped[str] = mapped_column(String(16), server_default="planner")
    created_at: Mapped[datetime] = _created_at()


class UserSession(Base):
    """A logged-in browser (brief §13.1). The browser holds two random tokens:
    the session token in an HttpOnly cookie, and a CSRF token it must echo in
    a header on every change. The database keeps only their SHA-256.
    """

    __tablename__ = "sessions"

    id: Mapped[UUID] = _id()
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set by logout


class Region(Base):
    __tablename__ = "regions"
    __table_args__ = (
        CheckConstraint(
            _in("data_level", ("synthetic_fixture", "working_model", "validated")),
            name="data_level_known",
        ),
    )

    id: Mapped[UUID] = _id()
    slug: Mapped[str] = mapped_column(String(64), unique=True)  # e.g. "meden-rudnik"
    name: Mapped[str] = mapped_column(Text)
    bbox: Mapped[dict[str, Any]] = mapped_column(JSONB)  # WGS84 south/west/north/east
    data_level: Mapped[str] = mapped_column(String(32))
    # Closure, simulation settings, input hashes and catalog (regions.py).
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = _created_at()


class Scenario(Base):
    """The mandatory closure plus the catalog interventions a user picked."""

    __tablename__ = "scenarios"

    id: Mapped[UUID] = _id()
    region_id: Mapped[UUID] = mapped_column(ForeignKey("regions.id"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(Text)
    closed_osm_way: Mapped[int] = mapped_column(BigInteger)  # OSM ids pass 2^31
    # [{"id": "C1", "variant": "a"}, ...] from docs/decisions/0002-intervention-catalog.md
    interventions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = _created_at()


class Experiment(Base):
    """A planned group of simulation jobs: a comparison or a "Find variants" search."""

    __tablename__ = "experiments"
    __table_args__ = (
        CheckConstraint(_in("kind", ("compare", "find_variants")), name="kind_known"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status_known"),
    )

    id: Mapped[UUID] = _id()
    scenario_id: Mapped[UUID] = mapped_column(ForeignKey("scenarios.id"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))  # frozen at creation
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShareLink(Base):
    """A read-only link to one finished experiment (brief §10.5). Anyone with the
    link sees the comparison without logging in, so only the token's SHA-256 is
    stored, and the link expires or can be revoked.
    """

    __tablename__ = "share_links"

    id: Mapped[UUID] = _id()
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Worker(Base):
    """A machine allowed to run jobs (brief §12.2). It proves who it is with a bearer token.

    Only the token's SHA-256 is stored: a database dump doesn't let anyone act
    as a worker. `python -m mova_api.workers add <name>` prints the token once.
    """

    __tablename__ = "workers"

    id: Mapped[UUID] = _id()
    name: Mapped[str] = mapped_column(String(64), unique=True)  # e.g. "valeri-laptop"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    engine_version: Mapped[str | None] = mapped_column(Text)  # reported at claim, e.g. "Eclipse SUMO sumo 1.28.0"
    created_at: Mapped[datetime] = _created_at()
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


ATTEMPT_OUTCOMES = ("running", "succeeded", "failed", "lease_expired", "cancelled")


class JobAttempt(Base):
    """One claim of a job by a worker, and how it ended (brief §12.3, §13.1).

    The jobs row only shows the current attempt; this keeps every one, so a
    lost worker, a retry or a late result can be shown afterwards.
    """

    __tablename__ = "job_attempts"
    __table_args__ = (
        CheckConstraint(_in("outcome", ATTEMPT_OUTCOMES), name="outcome_known"),
        UniqueConstraint("job_id", "number", name="uq_job_attempts_job_id_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)  # = jobs.attempt_id at claim time
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    worker_id: Mapped[UUID] = mapped_column(ForeignKey("workers.id"))
    number: Mapped[int] = mapped_column(Integer)  # 1, 2, 3
    outcome: Mapped[str] = mapped_column(String(16), server_default="running")
    error_code: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(Base):
    """One simulation run (brief §12.1), claimed by a worker under a lease (§12.3).

    A claim gives the job a new attempt_id and a random lease token (stored
    as its SHA-256). Heartbeat, complete and fail must present both while the
    lease is still valid, so a late answer from an old attempt changes nothing.
    """

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(_in("scenario_key", ("A", "B", "C")), name="scenario_key_known"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status_known"),
        CheckConstraint("attempts <= max_attempts", name="attempts_within_limit"),
        # The claim query takes the oldest queued job (FOR UPDATE SKIP LOCKED).
        Index("ix_jobs_status_created_at", "status", "created_at"),
    )

    id: Mapped[UUID] = _id()
    experiment_id: Mapped[UUID] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"))
    scenario_key: Mapped[str] = mapped_column(String(1))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)  # load factor, seeds, engine settings
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, server_default="3")
    attempt_id: Mapped[UUID | None] = mapped_column(unique=True)
    lease_token_hash: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_id: Mapped[UUID | None] = mapped_column(ForeignKey("workers.id"))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # comparison-contract fragment
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
