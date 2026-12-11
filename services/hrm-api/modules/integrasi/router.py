"""Halaman Integrasi modul: log event dan kirim ulang."""
from fastapi import APIRouter, Depends, Form, Request

from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import services

router = APIRouter(include_in_schema=False)


@router.get("/integrasi")
def integrasi(request: Request, f: str = "semua", q: str = "", p=Depends(butuh_menu("integrasi"))):
    f = f if f in services.SARINGAN else "semua"
    return render(request, "integrasi.html", aktif="integrasi", saring=f, cari=q,
                  events=services.daftar_event(f, q), jumlah=services.jumlah_saringan(),
                  modul=services.status_integrasi(hari_ini(request)),
                  gagal=services.event_gagal(), kode_galat=services.kode_galat)


@router.post("/integrasi/kirim-ulang")
def kirim_ulang(request: Request, csrf: str = Form(""), p=Depends(butuh_menu("integrasi"))):
    cek_csrf(request, csrf)
    n = services.kirim_ulang_gagal()
    return alihkan("/integrasi", f"{n} event dijadwalkan kirim ulang" if n else "Tidak ada event yang gagal")
