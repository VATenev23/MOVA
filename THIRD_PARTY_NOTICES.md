# Third-party components

MOVA's own code is licensed under the [GNU GPL v3](LICENSE). It uses the components below, each under its own licence. Versions are the ones installed and tested on 25 Nov 2026. The full licence texts come with each package (`node_modules/<name>/LICENSE`, the Python package metadata) or are on the linked pages.

## Data and map

| Component | Used for | Licence | Attribution |
|---|---|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) data | The street network of Meden Rudnik, building footprints for the assumed demand | ODbL 1.0 | "© OpenStreetMap contributors". Shown on the map, in the README and in `raw/osm.json` |
| [OpenFreeMap](https://openfreemap.org/) | Base map tiles and the dark style in the site (free, no key) | See openfreemap.org; the tiles contain OpenStreetMap data (ODbL) in the OpenMapTiles schema | Shown in the map's attribution control |
| [OpenMapTiles](https://openmaptiles.org/) | Schema of the base map tiles | BSD-3-Clause (code), CC-BY 4.0 (design) | Shown in the map's attribution control |

## Simulation

| Component | Version | Used for | Licence |
|---|---|---|---|
| [Eclipse SUMO](https://eclipse.dev/sumo/) (`eclipse-sumo` wheel: `sumo`, `netconvert`, `duarouter`) | 1.28.0 | Traffic simulation, network import from OSM, routing, emissions (HBEFA) | EPL-2.0 OR GPL-2.0-or-later |
| [sumolib](https://pypi.org/project/sumolib/) | 1.28.0 | Reading SUMO networks in Python | EPL-2.0 OR GPL-2.0-or-later |
| [pyproj](https://pyproj4.github.io/pyproj/) | 3.8.0 | SUMO metric coordinates → WGS84 | MIT |

## API and database

| Component | Version | Used for | Licence |
|---|---|---|---|
| [Python](https://www.python.org/) | 3.12 | API, worker, simulation | PSF License |
| [FastAPI](https://fastapi.tiangolo.com/) | 0.162 | The HTTP API | MIT |
| [Uvicorn](https://www.uvicorn.org/) | 0.54 | ASGI server | BSD-3-Clause |
| [SQLAlchemy](https://www.sqlalchemy.org/) | 2.1 | Database access | MIT |
| [Alembic](https://alembic.sqlalchemy.org/) | 1.20 | Database migrations | MIT |
| [psycopg](https://www.psycopg.org/) | 3.3 | PostgreSQL driver | LGPL-3.0-only |
| [Pydantic](https://docs.pydantic.dev/), pydantic-settings | 2.14, 2.16 | Request validation, settings | MIT |
| [argon2-cffi](https://argon2-cffi.readthedocs.io/) | 25.1 | Password hashing (argon2id) | MIT |
| [PostgreSQL](https://www.postgresql.org/) | 17 | Database and job queue | PostgreSQL License |

## Web app

| Component | Version | Used for | Licence |
|---|---|---|---|
| [React](https://react.dev/), react-dom | 19.3 | The user interface | MIT |
| [MapLibre GL JS](https://maplibre.org/) | 6.16 | The 3D map | BSD-3-Clause |
| [Manrope](https://github.com/sharanda/manrope) (`@fontsource-variable/manrope`) | 5.3 | The font | SIL OFL 1.1 |
| [Vite](https://vite.dev/), `@vitejs/plugin-react` | 8.3, 6.2 | Build and dev server | MIT |
| [TypeScript](https://www.typescriptlang.org/) | 7.0 | Type checking | Apache-2.0 |
| [oxlint](https://oxc.rs/) | 1.90 | Linting | MIT |

## Servers, tests and tools

| Component | Version | Used for | Licence |
|---|---|---|---|
| [Docker](https://www.docker.com/), Docker Compose | — | Running the API, database and site | Apache-2.0 |
| [Caddy](https://caddyserver.com/) | 2.10 | HTTPS and the public entrance on the server | Apache-2.0 |
| [pytest](https://pytest.org/) | 9 | Python tests | MIT |
| [httpx2](https://pypi.org/project/httpx2/) | 2.16 | HTTP client for the API tests | BSD-3-Clause |
| [jsonschema](https://python-jsonschema.readthedocs.io/) | 4.26 | Checking results against `packages/contracts` | MIT |
| [Playwright](https://playwright.dev/) (`@playwright/test`) | 1.56 | End-to-end test in the browser | Apache-2.0 |
| [GitHub Actions](https://github.com/features/actions) | — | Automatic checks on every pull request | Service |

## AI assistance

Parts of the code and documents were written with the help of Claude Code (Anthropic) and Codex (OpenAI). Every change went through the same tests and through review by the other team member.
