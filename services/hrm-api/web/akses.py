"""Dependency akses untuk route web."""
import hmac

from fastapi import Depends, HTTPException, Request

from core.sesi import COOKIE_SESI, baca_token_sesi
from modules.auth.services import pengguna_by_id

from . import menu
from .tampilan import COOKIE_CSRF


class PerluMasuk(Exception):
    def __init__(self, lanjut):
        self.lanjut = lanjut


def pengguna_aktif(request: Request):
    token = request.cookies.get(COOKIE_SESI)
    pid = baca_token_sesi(token, request.app.state.cfg["JWT_SECRET"]) if token else None
    # Dibaca ulang dari database setiap request: akun yang dinonaktifkan langsung tertolak.
    p = pengguna_by_id(pid) if pid else None
    if not p:
        raise PerluMasuk(request.url.path)
    request.state.pengguna = p
    return p


def butuh_menu(kunci):
    def cek(p=Depends(pengguna_aktif)):
        if not menu.boleh(p.peran, kunci):
            raise HTTPException(403)
        return p
    return cek


def cek_csrf(request: Request, token):
    asli = request.cookies.get(COOKIE_CSRF)
    if not asli or not token or not hmac.compare_digest(asli, token):
        raise HTTPException(400, "Formulir kedaluwarsa. Muat ulang halaman lalu kirim lagi.")
