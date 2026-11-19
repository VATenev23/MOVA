"""Run a worker. The token comes from the environment, never from the command line:

    MOVA_WORKER_TOKEN=... python -m mova_worker --api http://127.0.0.1:8000
    MOVA_WORKER_TOKEN=... python -m mova_worker --api http://127.0.0.1:8000 --until-empty

Without --until-empty it keeps asking for jobs every few seconds until stopped
(Ctrl+C). Several workers can run at once, on one machine or on several.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from simulation.sumo import Sumo

from .client import ApiClient, ApiError
from .job import process


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MOVA worker: runs SUMO jobs from the API.")
    parser.add_argument("--api", default=os.environ.get("MOVA_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--work-dir", type=Path, default=Path(os.environ.get("MOVA_WORKER_DIR", "worker-data")))
    parser.add_argument("--poll-s", type=float, default=5.0, help="wait between claims when nothing is queued")
    parser.add_argument("--until-empty", action="store_true", help="stop when no job is queued")
    args = parser.parse_args(argv)

    token = os.environ.get("MOVA_WORKER_TOKEN")
    if not token:
        print("Set MOVA_WORKER_TOKEN (from `python -m mova_api.workers add <name>`).", file=sys.stderr)
        return 2
    client = ApiClient(args.api, token)
    sumo = Sumo.find()
    engine = sumo.version()
    print(f"Worker ready: {engine}, API {args.api}")

    while True:
        try:
            job = client.claim(engine)
        except ApiError as error:
            if error.status == 401:
                # A wrong or revoked token won't start working by waiting: say so and stop.
                print("The API refused the worker token (401). Check MOVA_WORKER_TOKEN, or create a new one "
                      "on the API machine: python -m mova_api.workers add <name>", file=sys.stderr)
                return 2
            # Anything else (API down, network gone) may pass: keep asking.
            print(f"Can't claim: {error}", file=sys.stderr)
            if args.until_empty:
                return 1
            time.sleep(args.poll_s)
            continue
        if job is None:
            if args.until_empty:
                print("No queued jobs.")
                return 0
            time.sleep(args.poll_s)
            continue
        key = job["params"]["scenario"]["key"]
        print(f"Job {job['job_id']} (scenario {key}, attempt {job['attempt']}) ...")
        started = time.perf_counter()
        try:
            outcome = process(client, job, sumo, args.work_dir)
        except ApiError as error:
            # The API went away mid-job. Nothing is reported; the lease runs
            # out and the job goes back to the queue for any worker (#23).
            print(f"Job {job['job_id']}: lost the API ({error}); it will be retried", file=sys.stderr)
            if args.until_empty:
                return 1
            time.sleep(args.poll_s)
            continue
        detail = f" ({outcome.detail})" if outcome.detail else ""
        print(f"Job {job['job_id']}: {outcome.status}{detail} in {time.perf_counter() - started:.1f} s")


if __name__ == "__main__":
    sys.exit(main())
