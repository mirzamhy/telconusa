"""Bentuk request dan response API. Dari sini FastAPI membuat dokumentasi OpenAPI otomatis."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, PlainSerializer

WIB = ZoneInfo("Asia/Jakarta")

# Waktu selalu dikirim ISO 8601 dengan zona +07:00 (aturan blueprint).
WaktuWIB = Annotated[datetime, PlainSerializer(
    lambda d: d.astimezone(WIB).isoformat(timespec="seconds"), return_type=str)]

KelompokKerja = Literal["KANTOR", "TEKNISI", "SUPPORT", "GUDANG"]
JenisDokumen = Literal["CUTI", "LEMBUR", "PAYROLL", "KARYAWAN_BARU", "PURCHASE_ORDER", "PEMBAYARAN_VENDOR",
                       "CREDIT_NOTE", "DISKON_PENJUALAN", "KONTRAK_B2B"]


def angka(nilai):
    """Decimal dari database jadi int kalau bulat (uang rupiah), selain itu float."""
    if isinstance(nilai, Decimal):
        return int(nilai) if nilai == nilai.to_integral_value() else float(nilai)
    return nilai


class IsiGalat(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    correlation_id: str | None = None


class Galat(BaseModel):
    error: IsiGalat


class TokenRequest(BaseModel):
    grant_type: Literal["client_credentials"]
    client_id: str = Field(examples=["SCM"])
    client_secret: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    scope: str


class Departemen(BaseModel):
    code: str
    name: str
    cost_center: str


class Jabatan(BaseModel):
    code: str
    name: str
    work_group: KelompokKerja


class Karyawan(BaseModel):
    employee_id: str = Field(examples=["EMP-0042"])
    name: str
    department: Departemen
    position: Jabatan
    area_code: str | None
    manager_id: str | None
    email: str | None
    phone: str | None
    status: str
    hire_date: date
    end_date: date | None


class PenerimaGaji(BaseModel):
    employee_id: str
    name: str
    bank_name: str | None
    account_number: str | None
    cost_center: str
    status: str


class KaryawanTersedia(BaseModel):
    employee_id: str
    name: str
    position: str
    area_code: str | None
    shift_code: str
    first_location: str | None
    certificates: list[str]


class HalamanKaryawanTersedia(BaseModel):
    data: list[KaryawanTersedia]
    page: int
    limit: int
    total: int


class LangkahPenyetuju(BaseModel):
    step: int
    employee_id: str | None
    name: str | None
    position: str | None
    on_behalf_of: str | None = Field(description="Diisi kalau penyetuju asli sedang mendelegasikan")
    due_in_working_days: int | None
    auto_approved: bool


class RantaiPenyetuju(BaseModel):
    employee_id: str
    doc_type: JenisDokumen
    amount: int | float | None
    approvers: list[LangkahPenyetuju]


class DepartemenAktif(Departemen):
    active_employees: int


class HalamanDepartemen(BaseModel):
    data: list[DepartemenAktif]
    page: int
    limit: int
    total: int


class Kehadiran(BaseModel):
    employee_id: str
    date: date
    status: str = Field(description="Status absensi, BELUM_ABSEN, atau TIDAK_TERJADWAL")
    shift_code: str | None
    check_in: WaktuWIB | None
    check_out: WaktuWIB | None
    location_valid: bool | None


class PusatBiaya(BaseModel):
    cost_center: str
    headcount: int
    gross: int
    employer_bpjs: int
    employee_bpjs: int
    pph21: int
    other_deductions: int
    net_pay: int
    total_cost: int


class TotalPayroll(BaseModel):
    headcount: int
    gross: int
    employer_bpjs: int
    employee_bpjs: int
    pph21: int
    net_pay: int
    total_cost: int


class RingkasanPayroll(BaseModel):
    payroll_run_id: str = Field(examples=["PAY-2026-11"])
    period_start: date
    period_end: date
    pay_date: date
    status: str
    currency: Literal["IDR"] = "IDR"
    cost_centers: list[PusatBiaya]
    totals: TotalPayroll


class KeputusanFinance(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    approver_id: str = Field(examples=["EMP-0004"])
    note: str | None = Field(None, description="Wajib diisi kalau REJECTED")
    journal_ref: str | None = Field(None, examples=["JV-2026-11-0099"])


class HasilKeputusan(BaseModel):
    payroll_run_id: str
    decision: Literal["APPROVED", "REJECTED"]
    status: str
    correlation_id: str


class EventMasuk(BaseModel):
    event_id: str = Field(examples=["evt_fin_000123"])
    event_type: str = Field(examples=["payroll.paid"])
    version: int = 1
    occurred_at: datetime | None = None
    source: str = Field(examples=["finance"])
    correlation_id: str | None = None
    data: dict[str, Any]


class BalasanEvent(BaseModel):
    event_id: str
    status: Literal["DIPROSES", "DIABAIKAN", "DUPLICATE"]


class Kesehatan(BaseModel):
    status: str
    module: str
    database: str
