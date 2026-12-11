"""Halaman Koneksi modul (Admin sistem): apakah HRM sedang tersambung ke CRM, SCM, dan Finance."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from modules.integrasi.outbox import MODUL
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, render

from . import alamat as alamat_layanan, services

router = APIRouter(include_in_schema=False)


@router.get("/koneksi")
async def koneksi(request: Request, p=Depends(butuh_menu("koneksi"))):
    # Pengecekan memanggil server kelompok lain, jadi dijalankan di thread supaya API tidak tertahan.
    modul = await run_in_threadpool(services.status_modul, request.app)
    alamat = await run_in_threadpool(services.alamat_publik, request.app.state.cfg)
    return render(request, "koneksi.html", aktif="koneksi", modul=modul, alamat=alamat,
                  basis=alamat_layanan.basis(request.app.state.cfg),
                  outbox=request.app.state.cfg.get("OUTBOX_OTOMATIS"))


@router.post("/koneksi/alamat")
def simpan_alamat(request: Request, crm: str = Form(""), scm: str = Form(""), finance: str = Form(""),
                  csrf: str = Form(""), p=Depends(butuh_menu("koneksi"))):
    cek_csrf(request, csrf)
    try:
        pesan = alamat_layanan.simpan(request.app.state.cfg, {"CRM": crm, "SCM": scm, "FINANCE": finance}, p.karyawan_id)
    except ValueError as exc:
        return alihkan("/koneksi", str(exc))
    return alihkan("/koneksi", f"Base URL disimpan: {pesan}")


# Didaftarkan sebelum /koneksi/{m}/uji; kalau tidak, "alamat" tertangkap sebagai {m} dan dijawab 404.
@router.post("/koneksi/alamat/uji")
def uji_alamat(request: Request, crm: str = Form(""), scm: str = Form(""), finance: str = Form(""),
               csrf: str = Form(""), p=Depends(butuh_menu("koneksi"))):
    cek_csrf(request, csrf)
    return alihkan("/koneksi", alamat_layanan.uji(request.app.state.cfg))


@router.post("/koneksi/{m}/uji")
async def uji_webhook(request: Request, m: str, csrf: str = Form(""), p=Depends(butuh_menu("koneksi"))):
    cek_csrf(request, csrf)
    if m not in MODUL:
        raise HTTPException(404)
    pesan = await run_in_threadpool(services.kirim_event_uji, request.app.state.cfg, m)
    return alihkan("/koneksi", pesan)
