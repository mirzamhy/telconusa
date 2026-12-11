"""Semua endpoint /api/v1 untuk kelompok CRM, SCM, dan Finance."""
from fastapi import APIRouter

from core import db
from integrasi_api.event import router as r_event
from integrasi_api.karyawan import router as r_karyawan
from integrasi_api.payroll import router as r_payroll
from integrasi_api.schemas import Kesehatan
from integrasi_api.token import router as r_token

router = APIRouter(prefix="/api/v1")


@router.get("/health", response_model=Kesehatan, tags=["Lainnya"])
def health():
    db.satu("select 1")
    return {"status": "ok", "module": "hrm", "database": "ok"}


for r in (r_token, r_karyawan, r_payroll, r_event):
    router.include_router(r)
