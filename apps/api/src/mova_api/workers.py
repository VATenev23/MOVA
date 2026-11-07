"""Manage worker tokens (brief §12.2). Run from apps/api with DATABASE_URL set:

    python -m mova_api.workers add valeri-laptop    # prints the token once
    python -m mova_api.workers list
    python -m mova_api.workers revoke valeri-laptop

The token goes into the worker's environment, never into Git. The database
keeps only its SHA-256, so a lost token can't be shown again: revoke it and
add a new one.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .db import get_engine
from .queue import new_token, token_hash


def add(name: str) -> str:
    token = new_token()
    with get_engine().begin() as db:
        db.execute(text("INSERT INTO workers (name, token_hash) VALUES (:n, :h)"),
                   {"n": name, "h": token_hash(token)})
    return token


def revoke(name: str) -> bool:
    with get_engine().begin() as db:
        return db.execute(text(
            "UPDATE workers SET revoked_at = now() WHERE name = :n AND revoked_at IS NULL"
        ), {"n": name}).rowcount == 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage worker tokens.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="create a worker and print its token").add_argument("name")
    commands.add_parser("revoke", help="stop a worker's token from working").add_argument("name")
    commands.add_parser("list", help="show workers")
    args = parser.parse_args(argv)

    if args.command == "add":
        try:
            token = add(args.name)
        except IntegrityError:
            print(f"A worker named {args.name!r} already exists.", file=sys.stderr)
            return 1
        print(f"Worker {args.name!r} added. Its token (shown only now):\n{token}")
    elif args.command == "revoke":
        if not revoke(args.name):
            print(f"No active worker named {args.name!r}.", file=sys.stderr)
            return 1
        print(f"Worker {args.name!r} revoked.")
    else:
        with get_engine().connect() as db:
            rows = db.execute(text(
                "SELECT name, engine_version, last_seen_at, revoked_at FROM workers ORDER BY name"
            )).all()
        for row in rows:
            state = "revoked" if row.revoked_at else f"last seen {row.last_seen_at or 'never'}"
            print(f"{row.name}: {state}, {row.engine_version or 'engine unknown'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
