This feed is MADE UP for tests. It is not БургасБус data: the routes, times and trips are invented, only the stop codes, names and positions inside the study area are copied from `data/regions/meden-rudnik/transit.json` so the converter can be checked against it.

Used by `tests/unit/test_transit_gtfs.py`. Dates are in December 2026: Wed 2 Dec (weekday service `WD`), Sat 5 Dec (weekend service `WE`), Thu 10 Dec (service `WD_X` is removed by `calendar_dates.txt`), Fri 25 Dec (service `HOLI` is added).

| Route | Stops in the study area | Notes |
|---|---|---|
| 9 | 3Б, М11А, М12А (to the centre); М12Б, М11Б, 3А (back) | one trip at 24:10:00; one depot trip with no stop in the area; one trip back that skips М11Б |
| Б12 | М11А, М12А; М12Б, М11Б | one trip is on the removable service `WD_X` |
| 99 | М11А, М12А | not in the region's transit.json, so it must only be reported |

Terminal stops and `М10А`/`М10Б` (бл. 457) are outside the study area on purpose.
