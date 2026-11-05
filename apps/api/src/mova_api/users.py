"""Manage accounts (brief §14: no public sign-up, a test account per role).
Run from apps/api with DATABASE_URL set:

    python -m mova_api.users add planner@mova.test --role planner
    python -m mova_api.users add admin@mova.test --role admin
    python -m mova_api.users set-password planner@mova.test
    python -m mova_api.users list

The password is asked for twice and never shown or logged. For scripts, it
can come from the MOVA_NEW_PASSWORD environment variable instead.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .auth import hash_password, normalize_email
from .db import get_engine
from .models import ROLES

MIN_PASSWORD = 10


def _ask_password() -> str:
    password = os.environ.get("MOVA_NEW_PASSWORD")
    if password is None:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Again: ") != password:
            raise ValueError("the two passwords differ")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"the password needs at least {MIN_PASSWORD} characters")
    return password


def add(email: str, role: str, password: str) -> None:
    with get_engine().begin() as db:
        db.execute(text("INSERT INTO users (email, password_hash, role) VALUES (:e, :p, :r)"),
                   {"e": normalize_email(email), "p": hash_password(password), "r": role})


def set_password(email: str, password: str) -> bool:
    """Change the password and end every session of that user."""
    with get_engine().begin() as db:
        user_id = db.execute(text("UPDATE users SET password_hash = :p WHERE email = :e RETURNING id"),
                             {"p": hash_password(password), "e": normalize_email(email)}).scalar_one_or_none()
        if user_id is None:
            return False
        db.execute(text("UPDATE sessions SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL"),
                   {"u": user_id})
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage MOVA accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    add_cmd = commands.add_parser("add", help="create an account")
    add_cmd.add_argument("email")
    add_cmd.add_argument("--role", choices=ROLES, default="planner")
    commands.add_parser("set-password", help="change a password; ends that user's sessions").add_argument("email")
    commands.add_parser("list", help="show accounts")
    args = parser.parse_args(argv)

    try:
        if args.command == "add":
            add(args.email, args.role, _ask_password())
            print(f"Account {normalize_email(args.email)} ({args.role}) added.")
        elif args.command == "set-password":
            if not set_password(args.email, _ask_password()):
                print(f"No account {normalize_email(args.email)}.", file=sys.stderr)
                return 1
            print(f"Password changed; every session of {normalize_email(args.email)} ended.")
        else:
            with get_engine().connect() as db:
                for row in db.execute(text("SELECT email, role, created_at FROM users ORDER BY email")):
                    print(f"{row.email}: {row.role}, since {row.created_at:%Y-%m-%d}")
    except ValueError as error:
        print(f"Not done: {error}.", file=sys.stderr)
        return 1
    except IntegrityError:
        print(f"An account {normalize_email(args.email)} already exists.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
