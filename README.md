# Изпробвай града

> Промени улицата на екрана. Виж последствията за квартала. Намери по-добър вариант, преди да се промени реалният град.

Уеб приложение, което симулира затваряне на улица в реален район (Бургас, ж.к. Меден рудник), сравнява движението преди и след промяната и търси по-приемливи варианти за организация на движението. Симулациите се изпълняват паралелно от независими работници.

Проект за Националния есенен турнир по ИТ „Джон Атанасов“, направление „Разпределени приложения“.

## Състояние

Ранна разработка — концепцията е готова, кодът предстои. Пълното задание е в [PROJECT_BRIEF.md](PROJECT_BRIEF.md).

## Технологии

Python · FastAPI · PostgreSQL · [SUMO](https://eclipse.dev/sumo/) · React · TypeScript · MapLibre GL JS · Docker

## Стартиране

Нужни са Python 3.12+ и [SUMO](https://eclipse.dev/sumo/docs/Downloads.html) 1.28 с настроена променлива `SUMO_HOME`. Командите са за Windows PowerShell от главната папка на проекта.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e "packages/simulation[dev]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m simulation.stage0
```

`simulation.stage0` пуска едни и същи пътувания върху малка изкуствена мрежа — базов вариант (A) и със затворена улица (B) — и записва резултатите в `runs/stage0/<време>/`. Това проверява софтуера, а не трафика на Бургас.

## Лиценз

[GNU GPL v3.0](LICENSE). Картографски данни © участниците в [OpenStreetMap](https://www.openstreetmap.org/copyright).
