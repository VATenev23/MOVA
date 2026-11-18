# The site, built once and served by Caddy (deploy/compose.prod.yaml).
# Built from the repository root because the app imports the region files
# from data/regions (one copy, owned by the simulation side).

FROM node:24-alpine AS build
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
COPY data/regions/meden-rudnik/region.json /repo/data/regions/meden-rudnik/region.json
COPY data/regions/meden-rudnik/fixtures /repo/data/regions/meden-rudnik/fixtures
RUN npm run build

FROM caddy:2.10-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /repo/apps/web/dist /srv
