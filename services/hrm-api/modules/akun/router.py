"""Halaman Akun & peran (Admin, Staf HR, Manajer HR)."""
import re

from fastapi import APIRouter, Depends, Form, Request

from web import menu
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, render

from . import services
from .schemas import PILIHAN

router = APIRouter(include_in_schema=False)


def _halaman(request, status=200, **ctx):
    return render(request, "akun.html", status=status, aktif="akun", daftar=services.daftar_akun(),
                  pilihan=PILIHAN, label=menu.LABEL_PERAN, **ctx)


def _bersihkan(peran):
    return [x for x in peran if x in PILIHAN]


@router.get("/akun")
def daftar(request: Request, p=Depends(butuh_menu("akun"))):
    return _halaman(request)


@router.post("/akun")
def buat(request: Request, karyawan_id: str = Form(""), username: str = Form(""), password: str = Form(""),
         peran: list[str] = Form([]), csrf: str = Form(""), p=Depends(butuh_menu("akun"))):
    cek_csrf(request, csrf)
    username = username.strip().lower()
    peran = _bersihkan(peran)
    galat = None
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", username):
        galat = "Username 3 sampai 30 karakter: huruf kecil, angka, titik, minus, atau garis bawah."
    elif not 8 <= len(password) <= 1024:
        galat = "Password awal 8 sampai 1024 karakter."
    elif not peran:
        galat = "Pilih minimal satu peran."
    elif services.username_dipakai(username):
        galat = f"Username {username} sudah dipakai. Pilih yang lain."
    elif services.karyawan_punya_akun(karyawan_id):
        galat = "Karyawan ini sudah punya akun."
    if galat:
        return _halaman(request, status=400, galat=galat,
                        isian={"karyawan_id": karyawan_id, "username": username, "peran": peran})
    services.buat_akun(karyawan_id, username, password, peran)
    return alihkan("/akun", f"Akun {username} dibuat")


@router.post("/akun/{pengguna_id}/peran")
def ganti_peran(request: Request, pengguna_id: int, peran: list[str] = Form([]), csrf: str = Form(""),
                p=Depends(butuh_menu("akun"))):
    cek_csrf(request, csrf)
    peran = _bersihkan(peran)
    if not peran:
        return _halaman(request, status=400, galat="Pilih minimal satu peran.")
    if pengguna_id == p.pengguna_id and not menu.boleh(frozenset(peran), "akun"):
        return _halaman(request, status=400,
                        galat="Anda tidak bisa mencabut akses Akun & peran dari akun Anda sendiri.")
    services.ubah_peran(pengguna_id, peran)
    return alihkan("/akun", "Peran disimpan")


@router.post("/akun/{pengguna_id}/status")
def ganti_status(request: Request, pengguna_id: int, aktif: str = Form("1"), csrf: str = Form(""),
                 p=Depends(butuh_menu("akun"))):
    cek_csrf(request, csrf)
    if pengguna_id == p.pengguna_id:
        return _halaman(request, status=400, galat="Anda tidak bisa menonaktifkan akun Anda sendiri.")
    services.ubah_status(pengguna_id, aktif == "1")
    return alihkan("/akun", "Akun diaktifkan" if aktif == "1" else "Akun dinonaktifkan")


@router.post("/akun/{pengguna_id}/password")
def ganti_password(request: Request, pengguna_id: int, password: str = Form(""), csrf: str = Form(""),
                   p=Depends(butuh_menu("akun"))):
    cek_csrf(request, csrf)
    if not 8 <= len(password) <= 1024:
        return _halaman(request, status=400, galat="Password baru 8 sampai 1024 karakter.")
    services.atur_password(pengguna_id, password)
    return alihkan("/akun", "Password diatur ulang")
