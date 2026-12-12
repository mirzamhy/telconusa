"""Halaman Rekrutmen (Staf HR)."""
from datetime import date

import requests
from fastapi import APIRouter, Depends, Form, HTTPException, Request

from core.errors import ApiError, GagalPutus
from integrasi_api.telconusa_peta import departemen as peta_departemen
from modules.integrasi.klien import cek_anggaran
from modules.karyawan import services as karyawan_services
from modules.karyawan.akses import pesan_akses
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import services
from .schemas import TAHAP_SELEKSI

router = APIRouter(include_in_schema=False)


def _jalankan(tujuan, fungsi, *args):
    try:
        return alihkan(tujuan, fungsi(*args))
    except GagalPutus as e:
        return alihkan(tujuan, str(e))


# ---------- Rekrutmen dan onboarding ----------

@router.get("/rekrutmen")
def rekrutmen(request: Request, u=Depends(butuh_menu("rekrut"))):
    hari = hari_ini(request)
    pelamar = services.daftar_pelamar()
    return render(request, "hr/rekrutmen.html", aktif="rekrut", hari=hari, pelamar=pelamar,
                  seleksi={p["pelamar_id"]: services.seleksi_pelamar(p["pelamar_id"]) for p in pelamar
                           if p["status_lamaran"] in ("SELEKSI", "DITAWARI", "BARU")},
                  onboarding=services.daftar_onboarding(), tahap=TAHAP_SELEKSI, **karyawan_services.pilihan_form())


@router.post("/rekrutmen/pelamar")
def pelamar(request: Request, jabatan_id: int = Form(...), nama: str = Form(""), email: str = Form(""),
            telepon: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("rekrut"))):
    cek_csrf(request, csrf)
    return _jalankan("/rekrutmen", services.tambah_pelamar, jabatan_id, nama, email, telepon, hari_ini(request))


@router.post("/rekrutmen/{pid}/seleksi")
def seleksi(request: Request, pid: int, tahap: str = Form(""), hasil: str = Form(""), catatan: str = Form(""),
            csrf: str = Form(""), u=Depends(butuh_menu("rekrut"))):
    cek_csrf(request, csrf)
    return _jalankan("/rekrutmen", services.catat_seleksi, pid, tahap, hasil, catatan, hari_ini(request))


@router.post("/rekrutmen/{pid}/mundur")
def pelamar_mundur(request: Request, pid: int, csrf: str = Form(""), u=Depends(butuh_menu("rekrut"))):
    cek_csrf(request, csrf)
    return _jalankan("/rekrutmen", services.mundur, pid)


@router.post("/rekrutmen/{pid}/terima")
def terima(request: Request, pid: int, tgl_masuk: date = Form(...), gaji: int = Form(...), area_id: int = Form(...),
           atasan_id: str = Form(""), ptkp: str = Form("TK/0"), csrf: str = Form(""), u=Depends(butuh_menu("rekrut"))):
    cek_csrf(request, csrf)
    p = next((x for x in services.daftar_pelamar() if x["pelamar_id"] == pid), None)
    if not p:
        raise HTTPException(404)
    # Rancangan: cek anggaran Finance sebelum menerima karyawan baru. Kalau Finance belum terhubung, dicatat di pesan.
    catatan = ""
    try:
        pusat_biaya = peta_departemen(p["departemen"])[1]
        hasil = cek_anggaran(request.app.state.cfg, pusat_biaya, gaji * 12, tgl_masuk.year, f"Rekrutmen {p['jabatan']}")
        if isinstance(hasil, dict) and hasil.get("approved") is False:
            return alihkan("/rekrutmen", f"Finance menolak: anggaran {pusat_biaya} tidak cukup.")
    except ApiError as e:
        if e.code == "PARTNER_NOT_CONFIGURED":
            catatan = " Cek anggaran dilewati karena koneksi ke API Finance belum diatur di .env."
        else:
            catatan = f" Cek anggaran ke Finance belum bisa dilakukan ({e.message}), mohon konfirmasi manual."
    except requests.RequestException as e:
        catatan = f" Cek anggaran ke Finance belum bisa dilakukan ({getattr(e, 'message', e.__class__.__name__)}), mohon konfirmasi manual."
    try:
        kid, akses, email = services.terima_pelamar(pid, tgl_masuk, gaji, area_id, atasan_id, ptkp, u.karyawan_id,
                                                    request.app.state.cfg.get("DEMO_PASSWORD"))
    except GagalPutus as e:
        return alihkan("/rekrutmen", str(e))
    return alihkan(f"/karyawan/{kid}", f"{p['nama_lengkap']} diterima sebagai {kid}. {pesan_akses(kid, akses, email)} "
                                       f"Event employee.hired dikirim.{catatan}")


@router.post("/rekrutmen/onboarding/{kid}/selesai")
def onboarding_selesai(request: Request, kid: str, csrf: str = Form(""), u=Depends(butuh_menu("rekrut"))):
    cek_csrf(request, csrf)
    return _jalankan("/rekrutmen", services.selesai_onboarding, kid, hari_ini(request))
