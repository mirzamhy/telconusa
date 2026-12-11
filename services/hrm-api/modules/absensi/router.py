"""Absensi saya, jadwal saya, kehadiran tim, absensi & shift (Staf HR)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, Request

from core.errors import GagalPutus
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import services
from .schemas import JENIS_KOREKSI

router = APIRouter(include_in_schema=False)


def _jalankan(tujuan, fungsi, *args):
    try:
        return alihkan(tujuan, fungsi(*args))
    except GagalPutus as e:
        return alihkan(tujuan, str(e))


def _bulan(teks, hari):
    try:
        y, m = map(int, teks.split("-"))
        return date(y, m, 1)
    except (ValueError, AttributeError):
        return hari.replace(day=1)


# ---------- Absensi saya ----------

@router.get("/absensi-saya")
def absensi_saya(request: Request, bulan: str = "", u=Depends(butuh_menu("absen"))):
    hari = hari_ini(request)
    awal = _bulan(bulan, hari)
    akhir = min((awal + timedelta(days=32)).replace(day=1) - timedelta(days=1), hari)
    return render(request, "saya/absensi.html", aktif="absen", hari=hari, awal=awal,
                  riwayat=services.riwayat_absen(u.karyawan_id, awal, akhir) if akhir >= awal else [],
                  rekap=services.rekap_absen(u.karyawan_id, awal, akhir), jadwal=services.jadwal_hari(u.karyawan_id, hari),
                  hari_ini_absen=next(iter(services.riwayat_absen(u.karyawan_id, hari, hari)), None),
                  koreksi=services.koreksi_saya(u.karyawan_id), jenis_koreksi=JENIS_KOREKSI,
                  sebelum=(awal - timedelta(days=1)).replace(day=1), sesudah=(awal + timedelta(days=32)).replace(day=1))


@router.post("/absensi-saya/masuk")
def masuk(request: Request, csrf: str = Form(""), u=Depends(butuh_menu("absen"))):
    cek_csrf(request, csrf)
    return _jalankan("/absensi-saya", services.absen_masuk, u.karyawan_id, hari_ini(request))


@router.post("/absensi-saya/pulang")
def pulang(request: Request, csrf: str = Form(""), u=Depends(butuh_menu("absen"))):
    cek_csrf(request, csrf)
    return _jalankan("/absensi-saya", services.absen_pulang, u.karyawan_id, hari_ini(request))


@router.post("/absensi-saya/koreksi")
def ajukan_koreksi(request: Request, tanggal: date = Form(...), jenis: str = Form(""), jam_masuk: str = Form(""),
            jam_pulang: str = Form(""), alasan: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("absen"))):
    cek_csrf(request, csrf)
    return _jalankan("/absensi-saya", services.ajukan_koreksi, u.karyawan_id, tanggal, jenis, jam_masuk or None,
                     jam_pulang or None, alasan, hari_ini(request))


# ---------- Jadwal shift ----------

@router.get("/jadwal-saya")
def jadwal_saya(request: Request, geser: int = 0, u=Depends(butuh_menu("jadwal"))):
    hari = hari_ini(request)
    geser = max(-8, min(geser, 8))
    senin = hari - timedelta(days=hari.weekday()) + timedelta(weeks=geser)
    hari14 = services.jadwal_rentang(u.karyawan_id, senin, senin + timedelta(days=13))
    return render(request, "saya/jadwal.html", aktif="jadwal", hari=hari, geser=geser, senin=senin,
                  minggu=[hari14[:7], hari14[7:]],
                  jumlah_pagi=sum(1 for d in hari14 if d["status_jadwal"] == "TERJADWAL" and d["jam_mulai"].hour < 12))


# ---------- Kehadiran tim ----------

@router.get("/tim")
def tim(request: Request, bulan: str = "", u=Depends(butuh_menu("tim"))):
    hari = hari_ini(request)
    try:
        y, m = map(int, bulan.split("-"))
        awal = date(y, m, 1)
    except ValueError:
        awal = hari.replace(day=1)
    akhir = (awal + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return render(request, "hr/tim.html", aktif="tim", hari=hari, awal=awal, akhir=akhir,
                  tim=services.rekap_tim(u.karyawan_id, awal, akhir, hari),
                  sebelum=(awal - timedelta(days=1)).replace(day=1), sesudah=akhir + timedelta(days=1))


# ---------- Absensi & shift ----------

@router.get("/absensi")
def absensi(request: Request, geser: int = 0, kelompok: str = "", u=Depends(butuh_menu("absensi"))):
    hari = hari_ini(request)
    senin = hari - timedelta(days=hari.weekday()) + timedelta(weeks=max(-8, min(geser, 8)))
    kelompok = kelompok if kelompok in ("TEKNISI", "SUPPORT", "GUDANG", "KANTOR") else ""
    orang, hari7, grid = services.jadwal_semua(senin, 7, kelompok or None)
    ada_shift = {kid for kid, sel in grid.items() if any(b["jenis"] == "shift" for c in sel for b in c)}
    return render(request, "hr/absensi.html", aktif="absensi", hari=hari, geser=geser, kelompok=kelompok,
                  jumlah_shift=sum(1 for sel in grid.values() for c in sel for b in c if b["jenis"] == "shift"),
                  belum_jadwal=sum(1 for o in orang if o["kelompok_kerja"] != "KANTOR" and o["karyawan_id"] not in ada_shift),
                  orang=orang, hari7=hari7, grid=grid, shift=services.daftar_shift(), koreksi=services.antrean_koreksi(),
                  rekap=services.rekap_hari(hari), jenis_koreksi=JENIS_KOREKSI, semua=services.karyawan_aktif())


@router.post("/absensi/jadwal")
async def atur_jadwal(request: Request, u=Depends(butuh_menu("absensi"))):
    form = await request.form()
    cek_csrf(request, form.get("csrf"))
    try:
        mulai, akhir = date.fromisoformat(form.get("mulai", "")), date.fromisoformat(form.get("akhir", ""))
    except ValueError:
        return alihkan("/absensi", "Isi tanggal mulai dan akhir.")
    return _jalankan("/absensi", services.atur_shift, form.getlist("karyawan"), mulai, akhir, form.get("shift", ""),
                     form.get("lokasi", ""), form.get("lewati") == "1", hari_ini(request))


@router.post("/absensi/koreksi/{koreksi_id}")
def koreksi(request: Request, koreksi_id: int, keputusan: str = Form(""), csrf: str = Form(""),
            u=Depends(butuh_menu("absensi"))):
    cek_csrf(request, csrf)
    return _jalankan("/absensi", services.putuskan_koreksi, u.karyawan_id, koreksi_id, keputusan == "setuju")
