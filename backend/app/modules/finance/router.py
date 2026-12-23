"""Combines the finance sub-routers."""
from fastapi import APIRouter

from app.modules.finance import expenses, invoices, payments, reports, setup

router = APIRouter()
for _m in (setup, invoices, payments, expenses, reports):
    router.include_router(_m.router)
