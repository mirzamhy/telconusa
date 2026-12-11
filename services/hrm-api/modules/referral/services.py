"""Kode referral staf marketing/sales dan pemakaiannya."""
import re

from core import db
from core.errors import GagalPutus

JABATAN_REFERRAL = ("Sales Manager", "Sales Executive", "Staf Marketing")


def daftar():
    return db.semua("""
        select r.kode, r.karyawan_id, k.nama_lengkap, r.is_aktif, r.dibuat_pada,
               (select count(*) from hrm.pemakaian_referral p where p.kode = r.kode) as dipakai,
               (select count(*) from hrm.pemakaian_referral p where p.kode = r.kode) * 10000 as bonus
          from hrm.kode_referral r join hrm.karyawan k using (karyawan_id)
         order by r.dibuat_pada desc""", ())


def kandidat():
    """Karyawan marketing/sales aktif yang belum punya kode."""
    return db.semua("""
        select k.karyawan_id, k.nama_lengkap, j.nama_jabatan
          from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
         where k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')
           and j.nama_jabatan = any(%s)
           and not exists (select 1 from hrm.kode_referral r where r.karyawan_id = k.karyawan_id)
         order by k.nama_lengkap""", (list(JABATAN_REFERRAL),))


def buat(employee_code, custom_code, pembuat):
    kode_karyawan = (employee_code or "").strip().upper()
    row = db.satu("""
        select k.karyawan_id, j.nama_jabatan
          from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
         where k.karyawan_id = %s and k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')""",
                  (kode_karyawan,))
    if not row:
        raise GagalPutus("Karyawan tidak ditemukan atau sudah tidak aktif.")
    if row["nama_jabatan"] not in JABATAN_REFERRAL:
        raise GagalPutus(f"{kode_karyawan} ({row['nama_jabatan']}) bukan staf marketing atau sales.")
    kode = (custom_code or "REF-" + kode_karyawan.replace("-", "")).strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{4,30}", kode):
        raise GagalPutus("Kode referral 4-30 karakter: huruf, angka, atau tanda hubung.")
    if db.satu("select 1 from hrm.kode_referral where kode = %s or karyawan_id = %s", (kode, kode_karyawan)):
        raise GagalPutus(f"Sudah ada kode referral untuk {kode_karyawan} atau kode {kode}.")
    with db.transaksi() as conn:
        conn.execute("insert into hrm.kode_referral (kode, karyawan_id, dibuat_oleh) values (%s, %s, %s)",
                     (kode, kode_karyawan, pembuat))
    return kode


def ubah_status(kode, aktif):
    row = db.satu("update hrm.kode_referral set is_aktif = %s where kode = %s returning kode", (aktif, kode))
    if not row:
        raise GagalPutus(f"Kode {kode} tidak ditemukan.")
    return f"Kode {kode} {'diaktifkan' if aktif else 'dinonaktifkan'}."
