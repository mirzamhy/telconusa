"""Halaman masuk dan keluar dashboard."""
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from core.sesi import (
    COOKIE_SESI,
    DURASI_DETIK,
    buat_token_sesi,
    cek_password,
    perlu_hash_ulang,
)
from modules.akun import services as akun_services
from web import menu
from web.akses import cek_csrf
from web.tampilan import render

from . import services

router = APIRouter(include_in_schema=False)


def _lanjut_aman(lanjut):
    return lanjut if lanjut and lanjut.startswith("/") and not lanjut.startswith("//") else "/"


_HOST_LOKAL = {"localhost", "127.0.0.1", "::1"}


def _password_demo(request):
    """Password demo dikirim ke browser yang membuka dashboard langsung di laptop ini.
    Lewat alamat publik (ngrok) hanya bila DEMO_PASSWORD_PUBLIK=1, karena siapa pun yang
    punya tautannya jadi bisa masuk sebagai akun demo mana saja."""
    cfg = request.app.state.cfg
    if request.url.hostname not in _HOST_LOKAL and not cfg.get("DEMO_PASSWORD_PUBLIK"):
        return None
    return cfg.get("DEMO_PASSWORD")


def _demo(request):
    if not request.app.state.cfg.get("DEMO"):
        return []
    password = _password_demo(request)
    return [{"username": p.username, "nama": p.nama, "jabatan": p.jabatan, "karyawan_id": p.karyawan_id,
             "peran_label": menu.label_peran(p.peran), "password": password}
            for p in services.pengguna_demo([u for _, u, _ in akun_services.AKUN_DEMO])]


@router.get("/masuk")
def form_masuk(request: Request, lanjut: str = "/"):
    return render(request, "masuk.html", judul="Masuk", lanjut=_lanjut_aman(lanjut), demo=_demo(request))


@router.post("/masuk")
def proses_masuk(request: Request, username: str = Form(""), password: str = Form(""),
                 csrf: str = Form(""), lanjut: str = Form("/")):
    cek_csrf(request, csrf)
    pembatas = request.app.state.pembatas_login
    u = username.strip().lower()
    lanjut = _lanjut_aman(lanjut)

    def gagal(pesan):
        return render(request, "masuk.html", status=400, judul="Masuk", galat=pesan, username=username,
                      lanjut=lanjut, demo=_demo(request))

    if not pembatas.boleh(u):
        return gagal("Terlalu banyak percobaan. Coba lagi dalam 10 menit.")
    row = services.pengguna_login(u)
    if not cek_password(password, row["password_hash"] if row else None) or not row["is_aktif"]:
        pembatas.catat_gagal(u)
        return gagal("Username atau password salah.")
    if perlu_hash_ulang(row["password_hash"]):
        akun_services.atur_password(row["pengguna_id"], password)  # scrypt lama diganti Argon2

    pembatas.reset(u)
    services.catat_login(row["pengguna_id"])
    resp = RedirectResponse(lanjut, status_code=303)
    resp.set_cookie(COOKIE_SESI, buat_token_sesi(row["pengguna_id"], request.app.state.cfg["JWT_SECRET"]),
                    max_age=DURASI_DETIK, httponly=True, samesite="lax", path="/",
                    secure=request.url.scheme == "https")
    return resp


@router.post("/keluar")
def keluar(request: Request, csrf: str = Form("")):
    cek_csrf(request, csrf)
    resp = RedirectResponse("/masuk", status_code=303)
    resp.delete_cookie(COOKIE_SESI, path="/")
    return resp
