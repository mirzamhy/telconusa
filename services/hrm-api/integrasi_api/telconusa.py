"""Kontrak monorepo TelcoNusa (github.com/mirzamhy/telconusa, contracts/openapi/hrm.yaml).

Kelompok lain di monorepo cukup mengisi HRM_API_URL dengan alamat ngrok HRM ini. Bedanya dengan
kontrak blueprint (token per kelompok, POST /api/v1/events):

  - Token layanan dibuat sendiri oleh tiap modul, ditandatangani JWT_SECRET bersama
    (role SERVICE, scopes berupa list). Di sini disebut TELCONUSA_JWT_SECRET.
  - Login karyawan untuk semua aplikasi internal lewat POST /api/v1/auth/login (email + password).
  - Event masuk ke POST /internal/events, header X-TelcoNusa-Signature = HMAC SHA-256 hex dengan
    HMAC_WEBHOOK_SECRET bersama (di sini TELCONUSA_HMAC_SECRET).

GET /employees/available dan GET /employees/{id} dipakai kedua kontrak; bentuk jawabannya
dipilih dari jenis token pemanggil (lihat core.keamanan.butuh_scope).
"""
import hashlib
import hmac
import re
import time
from datetime import date, datetime

import jwt
from fastapi import APIRouter, Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError

from core import db, jejak
from core.errors import ApiError
from core.sesi import cek_password
from core.waktu import WIB
from integrasi_api import telconusa_peta as peta
from modules.kinerja import aktivitas

router = APIRouter(tags=["TelcoNusa (monorepo)"])
bearer = HTTPBearer(auto_error=False)

SERVICE = "SERVICE"
MODUL = ("CRM", "SCM", "FINANCE")


# ---------- Token ----------

def buat_token(cfg, klaim, menit=None):
    sekarang = int(time.time())
    detik = (menit or cfg.get("TELCONUSA_JWT_MENIT", 480)) * 60
    return jwt.encode({**klaim, "iat": sekarang, "exp": sekarang + detik}, cfg["TELCONUSA_JWT_SECRET"],
                      algorithm="HS256")


def token_layanan_hrm(cfg, scopes):
    """Token layanan HRM untuk memanggil API modul lain di monorepo (berumur 5 menit)."""
    return buat_token(cfg, {"sub": "svc:hrm", "role": SERVICE, "scopes": list(scopes)}, menit=5)


def baca_token(cfg, token):
    """Klaim token monorepo, atau None kalau bukan token monorepo yang sah."""
    secret = cfg.get("TELCONUSA_JWT_SECRET")
    if not secret or not token:
        return None
    try:
        klaim = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return klaim if klaim.get("role") else None


def modul_dari_klaim(klaim):
    """'svc:crm' -> 'CRM'."""
    sub = str(klaim.get("sub", ""))
    return sub.split(":", 1)[1].upper() if sub.startswith("svc:") else None


def pengguna_telconusa(request: Request, kred: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if kred is None:
        raise ApiError(401, "UNAUTHORIZED", "Header Authorization: Bearer <token> wajib ada")
    klaim = baca_token(request.app.state.cfg, kred.credentials)
    if not klaim or klaim.get("role") == SERVICE:
        raise ApiError(401, "UNAUTHORIZED", "Token login karyawan tidak valid atau sudah kedaluwarsa")
    return klaim


# ---------- Data karyawan ----------

_SQL_KARYAWAN = """
select k.karyawan_id, k.nama_lengkap, k.email_kantor, k.status_kerja, j.nama_jabatan, j.kelompok_kerja,
       d.nama_departemen, a.kota,
       exists (select 1 from hrm.cuti c
                where c.karyawan_id = k.karyawan_id and c.status_pengajuan = 'DISETUJUI'
                  and %(hari)s between c.tgl_mulai and c.tgl_akhir) as sedang_cuti
  from hrm.karyawan k
  join hrm.jabatan j using (jabatan_id)
  join hrm.departemen d on d.departemen_id = j.departemen_id
  left join hrm.area_kerja a on a.area_id = k.area_id"""


def _status(row):
    if row["status_kerja"] == "AKTIF" and row["sedang_cuti"]:
        return "ON_LEAVE"
    return peta.STATUS.get(row["status_kerja"], row["status_kerja"])


def profil_pengguna(row):
    """Bentuk `user` di respons login dan /auth/me."""
    return {"code": row["karyawan_id"], "name": row["nama_lengkap"], "email": row["email_kantor"] or "",
            "role": peta.role(row["nama_jabatan"]), "department": peta.departemen(row["nama_departemen"])[0],
            "city_code": peta.kota(row["kota"])}


def detail_karyawan(karyawan_id, hari):
    row = db.satu(_SQL_KARYAWAN + " where k.karyawan_id = %(k)s", {"k": karyawan_id, "hari": hari})
    if not row:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", f"Karyawan {karyawan_id} tidak ditemukan")
    dep, cc = peta.departemen(row["nama_departemen"])
    return {"employee_code": row["karyawan_id"], "full_name": row["nama_lengkap"], "role": peta.role(row["nama_jabatan"]),
            "department_code": dep, "cost_center_code": cc, "city_code": peta.kota(row["kota"]), "status": _status(row)}


def karyawan_tersedia(role, city_code, hari):
    """Daftar untuk Manajer CRM memilih teknisi: aktif dan tidak cuti, dengan is_busy dari event tiket."""
    jabatan = peta.jabatan_untuk_role(role) if role else list(peta.ROLE_JABATAN)
    if not jabatan:
        return []
    rows = db.semua("""
        select k.karyawan_id, k.nama_lengkap, a.kota,
               (select s.kode from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                 where js.karyawan_id = k.karyawan_id and js.tanggal = %(hari)s limit 1) as shift_kode,
               (select count(*) from hrm.tugas_tiket t
                 where t.karyawan_id = k.karyawan_id and t.status = 'DITUGASKAN') as tiket_buka,
               (select avg(r.skor) from hrm.rating_teknisi r where r.karyawan_id = k.karyawan_id) as rating
          from hrm.karyawan k
          join hrm.jabatan j using (jabatan_id)
          left join hrm.area_kerja a on a.area_id = k.area_id
         where k.status_kerja in ('AKTIF', 'PROBATION')
           and j.nama_jabatan = any(%(jabatan)s)
           and not exists (select 1 from hrm.cuti c
                            where c.karyawan_id = k.karyawan_id
                              and c.status_pengajuan in ('DISETUJUI', 'DISETUJUI_TAHAP_1')
                              and %(hari)s between c.tgl_mulai and c.tgl_akhir)
           and not exists (select 1 from hrm.absensi ab
                            where ab.karyawan_id = k.karyawan_id and ab.tgl_absensi = %(hari)s
                              and ab.status_absensi in ('ALPA', 'CUTI', 'SAKIT', 'IZIN'))
         order by k.karyawan_id""", {"hari": hari, "jabatan": jabatan})
    skor_bulan = aktivitas.skor_kpi(hari)   # KPI periode gaji berjalan, sama dengan halaman KPI karyawan
    hasil = []
    for r in rows:
        kota = peta.kota(r["kota"])
        if city_code and kota != city_code.upper():
            continue
        if r["karyawan_id"] in skor_bulan:
            kpi = float(skor_bulan[r["karyawan_id"]])
        elif r["rating"] is not None:
            kpi = round(float(r["rating"]) * 20, 1)   # rating 1-5 -> skala 100
        else:
            kpi = 0.0
        hasil.append({"employee_code": r["karyawan_id"], "full_name": r["nama_lengkap"], "city_code": kota,
                      "shift_name": peta.SHIFT.get(r["shift_kode"], "OFF") if r["shift_kode"] else "OFF",
                      "is_busy": r["tiket_buka"] > 0, "open_tickets": r["tiket_buka"], "kpi_score": kpi})
    # Yang bebas dan KPI-nya tinggi di atas, supaya Manajer CRM langsung melihat pilihan terbaik.
    return sorted(hasil, key=lambda x: (x["is_busy"], x["open_tickets"], -x["kpi_score"]))


def _hari(request):
    v = request.app.state.cfg.get("HARI_DEMO")
    return date.fromisoformat(v) if v else datetime.now(WIB).date()


# ---------- Login karyawan ----------

class Login(BaseModel):
    email: str = Field(examples=["rina@telkonusa.test"])
    password: str


def _cari_akun(email):
    return db.satu("""
        select p.pengguna_id, p.password_hash, p.is_aktif, k.karyawan_id
          from hrm.pengguna p join hrm.karyawan k using (karyawan_id)
         where lower(k.email_kantor) = lower(%(e)s) or p.username = lower(%(e)s)
         limit 1""", {"e": email.strip()})


def _wajib_aktif(cfg):
    if not cfg.get("TELCONUSA_JWT_SECRET"):
        raise ApiError(503, "TELCONUSA_NOT_CONFIGURED", "TELCONUSA_JWT_SECRET belum diisi di .env HRM")


@router.post("/api/v1/auth/login")
def login(body: Login, request: Request):
    """Login karyawan untuk semua aplikasi internal monorepo. Akun dibuat HR di dashboard HRM.
    Kolom email boleh diisi email kantor atau username dashboard HRM."""
    cfg = request.app.state.cfg
    _wajib_aktif(cfg)
    pembatas = request.app.state.pembatas_login
    kunci = "tn:" + body.email.strip().lower()
    if not pembatas.boleh(kunci):
        raise ApiError(429, "TOO_MANY_ATTEMPTS", "Terlalu banyak percobaan masuk. Coba lagi 10 menit lagi.")
    akun = _cari_akun(body.email)
    if not akun or not akun["is_aktif"] or not cek_password(body.password, akun["password_hash"]):
        pembatas.catat_gagal(kunci)
        raise ApiError(401, "INVALID_CREDENTIALS", "Email atau password salah")
    pembatas.reset(kunci)
    row = db.satu(_SQL_KARYAWAN + " where k.karyawan_id = %(k)s", {"k": akun["karyawan_id"], "hari": _hari(request)})
    if row["status_kerja"] in ("SUSPENDED", "RESIGNED", "TERMINATED"):
        raise ApiError(403, "EMPLOYEE_INACTIVE", f"Akun {row['karyawan_id']} berstatus {row['status_kerja']}")
    user = profil_pengguna(row)
    token = buat_token(cfg, {"sub": user["code"], "employee_code": user["code"], "name": user["name"],
                             "email": user["email"], "role": user["role"], "department": user["department"],
                             "city_code": user["city_code"]})
    db.satu("update hrm.pengguna set login_terakhir = now() where pengguna_id = %s returning 1", (akun["pengguna_id"],))
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.get("/api/v1/auth/me")
def saya(request: Request, klaim=Depends(pengguna_telconusa)):
    row = db.satu(_SQL_KARYAWAN + " where k.karyawan_id = %(k)s", {"k": klaim.get("sub"), "hari": _hari(request)})
    if not row:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Karyawan pada token tidak ditemukan")
    return {"user": profil_pengguna(row)}


# ---------- Referral ----------

class ReferralBaru(BaseModel):
    employee_code: str = Field(examples=["EMP-0047"])
    custom_code: str | None = Field(None, examples=["NUSA-RIZKY"])


@router.get("/api/v1/referrals/{code}")
def cek_referral(code: str):
    """Publik. Hanya nama staf dan status aktif, tanpa jumlah pemakaian."""
    row = db.satu("""select r.kode, r.is_aktif, k.karyawan_id, k.nama_lengkap, k.status_kerja
                       from hrm.kode_referral r join hrm.karyawan k using (karyawan_id)
                      where r.kode = upper(%s)""", (code.strip(),))
    if not row:
        raise ApiError(404, "REFERRAL_NOT_FOUND", f"Kode referral {code} tidak ditemukan")
    aktif = row["is_aktif"] and row["status_kerja"] in ("AKTIF", "PROBATION", "ONBOARDING")
    # employee_code dipakai CRM untuk mengisi sales_employee_id di event referral.used.
    return {"code": row["kode"], "employee_code": row["karyawan_id"],
            "employee_name": row["nama_lengkap"], "is_active": aktif}


@router.post("/api/v1/referrals", status_code=201)
def buat_referral(body: ReferralBaru, request: Request, klaim=Depends(pengguna_telconusa)):
    """HR membuat kode referral untuk staf marketing/sales."""
    if klaim.get("role") not in peta.ROLE_HR:
        raise ApiError(403, "FORBIDDEN", f"Role {klaim.get('role')} tidak boleh membuat kode referral")
    return simpan_referral(body.employee_code, body.custom_code, klaim.get("sub"), _hari(request))


def simpan_referral(employee_code, custom_code, pembuat, hari):
    k = detail_karyawan(employee_code.strip().upper(), hari)
    if k["role"] not in peta.ROLE_REFERRAL:
        raise ApiError(422, "NOT_MARKETING_STAFF", f"{k['employee_code']} ({k['role']}) bukan staf marketing atau sales")
    kode = (custom_code or "REF-" + k["employee_code"].replace("-", "")).strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{4,30}", kode):
        raise ApiError(422, "VALIDATION_FAILED", "Kode referral 4-30 karakter: huruf, angka, atau tanda hubung")
    with db.transaksi() as conn:
        lama = conn.execute("select kode, karyawan_id from hrm.kode_referral where kode = %s or karyawan_id = %s",
                            (kode, k["employee_code"])).fetchone()
        if lama:
            raise ApiError(409, "REFERRAL_EXISTS", f"Sudah ada kode {lama['kode']} untuk {lama['karyawan_id']}")
        conn.execute("insert into hrm.kode_referral (kode, karyawan_id, dibuat_oleh) values (%s, %s, %s)",
                     (kode, k["employee_code"], pembuat))
    return {"code": kode, "employee_code": k["employee_code"]}


# ---------- Event masuk ----------

def tanda_tangan_hex(secret, body_bytes):
    return hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()


@router.post("/internal/events")
async def terima_event(request: Request,
                       x_telconusa_signature: str | None = Header(None, description="HMAC SHA-256 hex dari body")):
    """Webhook gaya monorepo. event_id yang sama hanya diproses sekali."""
    from integrasi_api.event import simpan_dan_proses
    from integrasi_api.schemas import EventMasuk

    raw = await request.body()
    secret = request.app.state.cfg.get("TELCONUSA_HMAC_SECRET")
    sah = bool(secret and x_telconusa_signature
               and hmac.compare_digest(tanda_tangan_hex(secret, raw), x_telconusa_signature))
    try:
        event = EventMasuk.model_validate_json(raw)
    except ValidationError:
        if not sah:
            raise ApiError(401, "INVALID_SIGNATURE", "Signature event tidak valid atau tidak ada")
        raise ApiError(400, "VALIDATION_FAILED", "Envelope event harus memiliki event_id, event_type, source, data")
    sumber = event.source.upper()
    if not sah:
        if sumber in MODUL:
            jejak.catat(request.app, sumber, "event", "TELCONUSA_HMAC_SECRET belum diisi di .env" if not secret
                        else "tanda tangan X-TelcoNusa-Signature tidak cocok", False)
        raise ApiError(401, "INVALID_SIGNATURE", "Signature event tidak valid atau tidak ada")
    if sumber not in MODUL:
        raise ApiError(422, "VALIDATION_FAILED", f"source {event.source} tidak dikenal")
    hasil = await run_in_threadpool(simpan_dan_proses, event, sumber)
    jejak.catat(request.app, sumber, "event", f"{event.event_type} ({hasil['status']})")
    status = {"DUPLICATE": "duplicate_ignored", "DIABAIKAN": "ignored"}.get(hasil["status"], "processed")
    return {"status": status, "event_id": event.event_id}
