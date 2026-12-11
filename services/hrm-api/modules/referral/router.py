"""Halaman kode referral (Staf HR dan Manajer HR)."""
from fastapi import APIRouter, Depends, Form, Request

from core.errors import GagalPutus
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, render

from . import services

router = APIRouter(include_in_schema=False)


@router.get("/referral")
def halaman(request: Request, u=Depends(butuh_menu("referral"))):
    return render(request, "referral.html", aktif="referral",
                  daftar=services.daftar(), kandidat=services.kandidat())


@router.post("/referral")
def buat(request: Request, employee_code: str = Form(""), custom_code: str = Form(""),
         csrf: str = Form(""), u=Depends(butuh_menu("referral"))):
    cek_csrf(request, csrf)
    try:
        kode = services.buat(employee_code, custom_code, u.karyawan_id)
    except GagalPutus as e:
        return alihkan("/referral", str(e))
    return alihkan("/referral", f"Kode referral {kode} dibuat.")


@router.post("/referral/{kode}/status")
def status(request: Request, kode: str, aktif: str = Form(...), csrf: str = Form(""),
           u=Depends(butuh_menu("referral"))):
    cek_csrf(request, csrf)
    try:
        pesan = services.ubah_status(kode, aktif == "1")
    except GagalPutus as e:
        return alihkan("/referral", str(e))
    return alihkan("/referral", pesan)
