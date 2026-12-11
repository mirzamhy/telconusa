from datetime import date
from decimal import Decimal

from typing import get_args

from fastapi import APIRouter, Depends, Query, Request

from core import db
from core.errors import ApiError
from core.keamanan import butuh_scope
from integrasi_api import telconusa
from integrasi_api.schemas import (
    Galat,
    HalamanDepartemen,
    HalamanKaryawanTersedia,
    JenisDokumen,
    Karyawan,
    Kehadiran,
    KelompokKerja,
    PenerimaGaji,
    RantaiPenyetuju,
    angka,
)

router = APIRouter(tags=["Karyawan"])

GALAT = {401: {"model": Galat}, 403: {"model": Galat}, 404: {"model": Galat}, 422: {"model": Galat}}


class Halaman:
    """Paginasi ?page=1&limit=20 sesuai aturan blueprint."""
    def __init__(self, page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100)):
        self.page = page
        self.limit = limit

    def potong(self, rows):
        awal = (self.page - 1) * self.limit
        return {"data": rows[awal:awal + self.limit], "page": self.page, "limit": self.limit, "total": len(rows)}


def pastikan_karyawan_ada(karyawan_id):
    if not db.satu("select 1 from hrm.karyawan where karyawan_id = %s", (karyawan_id,)):
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", f"Karyawan {karyawan_id} tidak ditemukan")


@router.get("/employees/available", response_model=None,
            responses={200: {"model": HalamanKaryawanTersedia}, **GALAT})
def karyawan_tersedia(request: Request,
                      role: str = Query(..., description="Blueprint: KANTOR, TEKNISI, SUPPORT, GUDANG. "
                                                         "Monorepo TelcoNusa: TECHNICIAN, CS_AGENT, dst."),
                      area: str | None = Query(None, examples=["AREA-JKT-SEL"]),
                      city_code: str | None = Query(None, description="Monorepo TelcoNusa: JKT, BDG, SBY"),
                      tanggal: date | None = Query(None, alias="date"),
                      shift: str | None = Query(None, examples=["SFT-PAGI"]),
                      halaman: Halaman = Depends(),
                      modul: str = Depends(butuh_scope("employees:available", "employees:read"))):
    """Pekerja yang siap ditugaskan (dipanggil CRM). Syarat: aktif, terjadwal, tidak cuti atau alpa,
    tidak diskors, dan teknisi wajib punya sertifikat K3 ketinggian yang masih berlaku.

    Dengan token layanan monorepo TelcoNusa, jawabannya array sesuai contracts/openapi/hrm.yaml
    (employee_code, is_busy, open_tickets, kpi_score)."""
    if modul.kontrak == "telconusa":
        return telconusa.karyawan_tersedia(role, city_code, tanggal or telconusa._hari(request))
    if role not in get_args(KelompokKerja):
        raise ApiError(422, "VALIDATION_FAILED", "role harus KANTOR, TEKNISI, SUPPORT, atau GUDANG")
    rows = db.semua("select * from hrm.fn_karyawan_tersedia(%s, %s, %s, %s)",
                    (role, area, tanggal or date.today(), shift))
    data = [{"employee_id": r["karyawan_id"], "name": r["nama_lengkap"], "position": r["nama_jabatan"],
             "area_code": r["area_kode"], "shift_code": r["shift_kode"], "first_location": r["lokasi_tugas"],
             "certificates": r["sertifikat_aktif"]} for r in rows]
    return halaman.potong(data)


@router.get("/employees/{karyawan_id}", response_model=None, responses={200: {"model": Karyawan}, **GALAT})
def detail_karyawan(request: Request, karyawan_id: str, modul: str = Depends(butuh_scope("employees:read"))):
    """Data dan status karyawan. Tanpa gaji, NIK, NPWP, BPJS, dan rekening.
    Dengan token layanan monorepo TelcoNusa, bentuknya mengikuti contracts/openapi/hrm.yaml."""
    if modul.kontrak == "telconusa":
        return telconusa.detail_karyawan(karyawan_id, telconusa._hari(request))
    row = db.satu("select hrm.fn_json_karyawan(%s) as data", (karyawan_id,))
    if not row["data"]:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", f"Karyawan {karyawan_id} tidak ditemukan")
    return row["data"]


@router.get("/employees/{karyawan_id}/payee", response_model=PenerimaGaji, responses=GALAT)
def data_penerima_gaji(karyawan_id: str, modul: str = Depends(butuh_scope("employees:payee"))):
    """Rekening penerima gaji. Hanya Finance yang punya scope ini."""
    row = db.satu("select * from hrm.v_penerima_gaji where karyawan_id = %s", (karyawan_id,))
    if not row:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", f"Karyawan {karyawan_id} tidak ditemukan")
    return {"employee_id": row["karyawan_id"], "name": row["nama_lengkap"], "bank_name": row["nama_bank"],
            "account_number": row["nomor_rekening"], "cost_center": row["kode_pusat_biaya"],
            "status": row["status_kerja"]}


@router.get("/employees/{karyawan_id}/approvers", response_model=RantaiPenyetuju, responses=GALAT)
def rantai_penyetuju(karyawan_id: str, doc_type: JenisDokumen,
                     amount: Decimal | None = Query(None, description="Rupiah, persen (diskon), atau hari (cuti)"),
                     modul: str = Depends(butuh_scope("approvers:read"))):
    """Rantai penyetuju sesuai matriks approval blueprint, sudah memperhitungkan delegasi."""
    pastikan_karyawan_ada(karyawan_id)
    rows = db.semua("select * from hrm.fn_rantai_penyetuju(%s, %s, %s)", (karyawan_id, doc_type, amount))
    if not rows:
        raise ApiError(422, "NO_APPROVAL_RULE",
                       "Tidak ada aturan approval yang cocok. Untuk dokumen bernilai, amount wajib diisi.")
    langkah = [{"step": r["urutan"], "employee_id": r["penyetuju_id"], "name": r["nama_penyetuju"],
                "position": r["jabatan"], "on_behalf_of": r["atas_nama_id"],
                "due_in_working_days": r["batas_waktu_hari"], "auto_approved": r["otomatis"]} for r in rows]
    return {"employee_id": karyawan_id, "doc_type": doc_type, "amount": angka(amount), "approvers": langkah}


@router.get("/departments", response_model=HalamanDepartemen, responses=GALAT)
def daftar_departemen(halaman: Halaman = Depends(), modul: str = Depends(butuh_scope("departments:read"))):
    """Departemen dan kode pusat biaya (dipanggil Finance)."""
    rows = db.semua("select * from hrm.v_departemen order by kode")
    data = [{"code": r["kode"], "name": r["nama_departemen"], "cost_center": r["kode_pusat_biaya"],
             "active_employees": r["jumlah_karyawan_aktif"]} for r in rows]
    return halaman.potong(data)


@router.get("/attendance", response_model=Kehadiran, responses=GALAT)
def status_kehadiran(employee_id: str, tanggal: date | None = Query(None, alias="date"),
                     modul: str = Depends(butuh_scope("attendance:read"))):
    """Status kehadiran karyawan pada satu tanggal (dipanggil CRM)."""
    tanggal = tanggal or date.today()
    pastikan_karyawan_ada(employee_id)
    row = db.satu("""
        select ab.status_absensi, ab.jam_masuk, ab.jam_pulang, ab.lokasi_valid,
               js.status_jadwal, s.kode as shift_kode
          from hrm.karyawan k
          left join hrm.jadwal_shift js on js.karyawan_id = k.karyawan_id and js.tanggal = %(t)s
          left join hrm.shift s on s.shift_id = js.shift_id
          left join hrm.absensi ab on ab.karyawan_id = k.karyawan_id and ab.tgl_absensi = %(t)s
         where k.karyawan_id = %(k)s""", {"k": employee_id, "t": tanggal})
    if row["status_absensi"]:
        status = row["status_absensi"]
    elif row["status_jadwal"] == "TERJADWAL":
        status = "BELUM_ABSEN"
    else:
        status = "TIDAK_TERJADWAL"
    return {"employee_id": employee_id, "date": tanggal, "status": status, "shift_code": row["shift_kode"],
            "check_in": row["jam_masuk"], "check_out": row["jam_pulang"], "location_valid": row["lokasi_valid"]}
