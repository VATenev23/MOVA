"""Prepare the demo state through the public API, locally or on the server.

docs/competition/demo.md starts with "the last run is C4 and the last search
is finished". On a fresh database (a new laptop, a rebuilt server) that state
had to be clicked together by hand. This script does it the same way the
site does, as the test planner:

1. "Намери варианти" (Find variants) from the closure only, waited to the end;
2. a comparison A / B / C with C4, so C4 is the last run.

    python deploy/demo-prep.py                                  # http://127.0.0.1:8000
    python deploy/demo-prep.py --api https://<IP>.sslip.io
    python deploy/demo-prep.py --with-buses                     # the C4 run with lines 9 and Б12

Workers must be running: the script only queues and waits, like the site.
The password is asked for (or MOVA_DEMO_PASSWORD), never taken as an argument.
Standard library only, so it runs from any Python 3.10+ without a venv.
Exit code 0 only if both experiments succeeded.
"""

from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request

TERMINAL = {"succeeded", "failed", "cancelled"}


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.csrf = ""
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None) -> dict | list:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if self.csrf:
            request.add_header("X-CSRF-Token", self.csrf)
        try:
            with self.opener.open(request, timeout=30) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            raise SystemExit(f"{method} {path}: HTTP {error.code} {detail}") from None
        except urllib.error.URLError as error:
            raise SystemExit(f"{method} {path}: can't reach {self.base} ({error.reason})") from None


def wait(api: Api, experiment: dict, timeout_s: float) -> dict:
    """Poll until the experiment ends; print progress when it changes."""
    started, last, last_change = time.monotonic(), None, time.monotonic()
    warned = False
    while experiment["status"] not in TERMINAL:
        if time.monotonic() - started > timeout_s:
            raise SystemExit(f"  gave up after {timeout_s / 60:.0f} min: {experiment['done']}/{experiment['total']}")
        progress = (experiment["status"], experiment["done"], experiment["total"], experiment.get("stage"))
        if progress != last:
            stage = f", stage {progress[3]}" if progress[3] else ""
            print(f"  {progress[0]}: {progress[1]}/{progress[2]} runs{stage}", flush=True)
            last, last_change, warned = progress, time.monotonic(), False
        elif not warned and time.monotonic() - last_change > 120:
            print("  no progress for 2 min: is a worker running? (python -m mova_worker --api ...)", flush=True)
            warned = True
        time.sleep(5)
        experiment = api.call("GET", f"/api/experiments/{experiment['id']}")
    return experiment


def report(experiment: dict) -> bool:
    jobs = experiment["jobs"]
    workers = sorted({j["worker"] for j in jobs if j.get("worker")})
    print(f"  {experiment['status']}: {experiment['done']}/{experiment['total']} runs, "
          f"workers: {', '.join(workers) or 'none'}")
    for job in jobs:
        if job["status"] != "succeeded":
            where = " ".join(str(job[k]) for k in ("candidate", "level", "seed") if job.get(k) is not None)
            print(f"    {job['key']} {where}: {job['status']} {job.get('error_code') or ''}".rstrip())
    return experiment["status"] == "succeeded"


def run(api: Api, region: str, interventions: list[str], kind: str, timeout_s: float, with_buses: bool = False) -> bool:
    scenario = api.call("POST", "/api/scenarios", {"region": region, "interventions": interventions})
    body = {"scenario_id": scenario["id"], "kind": kind}
    if with_buses:  # without the flag the request is the same as before buses (decision 0005)
        body["with_buses"] = True
    experiment = api.call("POST", "/api/experiments", body)
    print(f"{scenario['name']} ({kind}{', с автобуси' if with_buses else ''}): experiment {experiment['id']}", flush=True)
    return report(wait(api, experiment, timeout_s))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="the site's address (the API is under /api)")
    parser.add_argument("--email", default="planner@mova.test", help="a planner account")
    parser.add_argument("--region", default="meden-rudnik")
    parser.add_argument("--intervention", default="C4", help="the measure for the last comparison")
    parser.add_argument("--timeout-min", type=float, default=60, help="per experiment")
    parser.add_argument("--skip-search", action="store_true", help="only the comparison")
    parser.add_argument("--with-buses", action="store_true", help="run the comparison with lines 9 and Б12 (the search stays without)")
    args = parser.parse_args()

    api = Api(args.api)
    health = api.call("GET", "/api/health")
    print(f"{args.api}: {health}")
    password = os.environ.get("MOVA_DEMO_PASSWORD") or getpass.getpass(f"Password for {args.email}: ")
    login = api.call("POST", "/api/auth/login", {"email": args.email, "password": password})
    api.csrf = login["csrf_token"]
    print(f"logged in as {login['user']['email']} ({login['user']['role']})")
    regions = {r["slug"]: r for r in api.call("GET", "/api/regions")}
    if args.region not in regions:
        raise SystemExit(f"region {args.region} isn't registered: python -m mova_api.regions add ...")
    if args.with_buses and not regions[args.region].get("has_transit"):
        raise SystemExit(f"region {args.region} has no bus data (transit.json): run without --with-buses")

    timeout_s = args.timeout_min * 60
    ok = True
    if not args.skip_search:
        ok &= run(api, args.region, [], "find_variants", timeout_s)
    ok &= run(api, args.region, [args.intervention], "compare", timeout_s, args.with_buses)
    print("demo state ready" if ok else "NOT ready: see the runs above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
