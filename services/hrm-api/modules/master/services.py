"""Data master: departemen, jabatan, dan area kerja."""
import re

from core import db
from core.errors import GagalPutus

from .schemas import JENIS_LOKASI, KELOMPOK_KERJA

_AKTIF = "k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')"


def daftar_departemen():
    return db.semua(f"""select d.*, count(distinct j.jabatan_id) as jumlah_jabatan,
                               count(k.karyawan_id) filter (where {_AKTIF}) as jumlah_karyawan
                          from hrm.departemen d
                          left join hrm.jabatan j using (departemen_id)
                          left join hrm.karyawan k on k.jabatan_id = j.jabatan_id
                         group by d.departemen_id order by d.kode""")


def daftar_jabatan():
    return db.semua(f"""select j.*, d.nama_departemen, count(k.karyawan_id) filter (where {_AKTIF}) as jumlah_karyawan
                          from hrm.jabatan j join hrm.departemen d using (departemen_id)
                          left join hrm.karyawan k on k.jabatan_id = j.jabatan_id
                         group by j.jabatan_id, d.nama_departemen order by j.kode""")


def daftar_area():
    return db.semua(f"""select a.*, count(k.karyawan_id) filter (where {_AKTIF}) as jumlah_karyawan
                          from hrm.area_kerja a left join hrm.karyawan k using (area_id)
                         group by a.area_id order by a.kode""")


def _kode_berikut(conn, tabel, awalan):
    # tabel hanya "departemen" atau "jabatan" (dari kode ini sendiri, bukan dari input)
    r = conn.execute(f"select max(substr(kode, 5)::int) as n from hrm.{tabel}").fetchone()
    n = (r["n"] or 0) + 1
    if n > 99:
        raise GagalPutus(f"Kode {awalan} sudah mencapai 99.")
    return f"{awalan}-{n:02d}"


def tambah_departemen(nama, pusat_biaya):
    nama, pusat_biaya = (nama or "").strip(), (pusat_biaya or "").strip().upper()
    if len(nama) < 2:
        raise GagalPutus("Tulis nama departemen.")
    if not re.fullmatch(r"CC-[0-9]{3}", pusat_biaya):
        raise GagalPutus("Kode pusat biaya berbentuk CC-123.")
    with db.transaksi() as conn:
        if conn.execute("select 1 from hrm.departemen where kode_pusat_biaya = %s", (pusat_biaya,)).fetchone():
            raise GagalPutus(f"Pusat biaya {pusat_biaya} sudah dipakai departemen lain.")
        kode = _kode_berikut(conn, "departemen", "DEP")
        conn.execute("insert into hrm.departemen (kode, kode_pusat_biaya, nama_departemen) values (%s, %s, %s)",
                     (kode, pusat_biaya, nama))
    return f"Departemen {nama} ditambahkan ({kode})"


def tambah_jabatan(departemen_id, nama, kelompok, tunjangan):
    nama = (nama or "").strip()
    if len(nama) < 2:
        raise GagalPutus("Tulis nama jabatan.")
    if kelompok not in KELOMPOK_KERJA:
        raise GagalPutus("Pilih kelompok kerja.")
    if tunjangan < 0:
        raise GagalPutus("Tunjangan jabatan tidak boleh negatif.")
    with db.transaksi() as conn:
        if not conn.execute("select 1 from hrm.departemen where departemen_id = %s", (departemen_id,)).fetchone():
            raise GagalPutus("Departemen tidak ditemukan.")
        if conn.execute("select 1 from hrm.jabatan where lower(nama_jabatan) = lower(%s)", (nama,)).fetchone():
            raise GagalPutus(f"Jabatan {nama} sudah ada.")
        kode = _kode_berikut(conn, "jabatan", "POS")
        conn.execute("""insert into hrm.jabatan (kode, departemen_id, nama_jabatan, kelompok_kerja, tunjangan_jabatan)
                        values (%s, %s, %s, %s, %s)""", (kode, departemen_id, nama, kelompok, tunjangan))
    return f"Jabatan {nama} ditambahkan ({kode})"


def ubah_tunjangan(jabatan_id, tunjangan):
    if tunjangan < 0:
        raise GagalPutus("Tunjangan jabatan tidak boleh negatif.")
    if not db.satu("update hrm.jabatan set tunjangan_jabatan = %s where jabatan_id = %s returning jabatan_id",
                   (tunjangan, jabatan_id)):
        raise GagalPutus("Jabatan tidak ditemukan.")
    return "Tunjangan disimpan. Berlaku untuk periode payroll yang belum dihitung."


def tambah_area(kode, nama, kota, jenis, latitude, longitude, radius):
    kode, nama, kota = (kode or "").strip().upper(), (nama or "").strip(), (kota or "").strip()
    if not re.fullmatch(r"[A-Z0-9-]{3,20}", kode):
        raise GagalPutus("Kode area 3-20 karakter: huruf besar, angka, atau tanda hubung (contoh AREA-SBY).")
    if len(nama) < 2 or len(kota) < 2:
        raise GagalPutus("Tulis nama area dan kota.")
    if jenis not in JENIS_LOKASI:
        raise GagalPutus("Pilih jenis lokasi.")
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise GagalPutus("Koordinat tidak valid.")
    if radius <= 0:
        raise GagalPutus("Radius absensi harus lebih dari nol.")
    with db.transaksi() as conn:
        if conn.execute("select 1 from hrm.area_kerja where kode = %s", (kode,)).fetchone():
            raise GagalPutus(f"Kode area {kode} sudah dipakai.")
        conn.execute("""insert into hrm.area_kerja (kode, nama_area, kota, jenis_lokasi, latitude, longitude, radius_meter)
                        values (%s, %s, %s, %s, %s, %s, %s)""", (kode, nama, kota, jenis, latitude, longitude, radius))
    return f"Area {nama} ditambahkan"
