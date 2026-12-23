"""Combines the academics sub-routers. Each sub-module (attendance, timetable, assignments, exams,
report_cards) defines its own `router`; modules that do not exist yet are skipped."""
import importlib

from fastapi import APIRouter

router = APIRouter()

for _name in ("attendance", "timetable", "assignments", "exams", "report_cards"):
    _path = f"app.modules.academics.{_name}"
    try:
        _module = importlib.import_module(_path)
    except ModuleNotFoundError as exc:
        if exc.name == _path:
            continue
        raise
    router.include_router(_module.router)
