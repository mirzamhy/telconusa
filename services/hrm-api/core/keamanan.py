"""Cek JWT + scope untuk API integrasi, dan tanda tangan HMAC webhook."""
import hashlib
import hmac

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core import jejak
from core.errors import ApiError

bearer = HTTPBearer(auto_error=False)


class Pemanggil(str):
    """Nama modul pemanggil (str), ditambah kontrak yang dipakai: 'blueprint' atau 'telconusa'."""
    kontrak = "blueprint"


def _pemanggil(modul, kontrak):
    p = Pemanggil(modul)
    p.kontrak = kontrak
    return p


def _cek_telconusa(request, token, scope):
    """Token layanan monorepo TelcoNusa: role SERVICE, scopes list, ditandatangani JWT_SECRET bersama."""
    from integrasi_api.telconusa import SERVICE, baca_token, modul_dari_klaim
    klaim = baca_token(request.app.state.cfg, token)
    if not klaim:
        return None
    modul = modul_dari_klaim(klaim) or str(klaim.get("sub"))
    if klaim.get("role") != SERVICE:
        raise ApiError(403, "FORBIDDEN", "Endpoint ini hanya untuk token service")
    if scope not in (klaim.get("scopes") or []):
        jejak.catat(request.app, modul, "api", f"{request.method} {request.url.path} (403)", False)
        raise ApiError(403, "FORBIDDEN", f"Scope service kurang: {scope}")
    jejak.catat(request.app, modul, "api", f"{request.method} {request.url.path}")
    return _pemanggil(modul, "telconusa")


def butuh_scope(scope, scope_telconusa=None):
    """Dependency: cek JWT dan scope, lalu kembalikan modul pemanggil (Pemanggil, turunan str).
    Menerima token blueprint (dari POST /api/v1/auth/token) dan token layanan monorepo TelcoNusa."""
    def cek(request: Request, kred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
        if kred is None:
            raise ApiError(401, "UNAUTHORIZED", "Header Authorization: Bearer <token> wajib ada")
        tn = _cek_telconusa(request, kred.credentials, scope_telconusa or scope)
        if tn is not None:
            return tn
        try:
            klaim = jwt.decode(kred.credentials, request.app.state.cfg["JWT_SECRET"],
                               algorithms=["HS256"], issuer="hrm")
        except jwt.PyJWTError:
            raise ApiError(401, "UNAUTHORIZED", "Token tidak valid atau sudah kedaluwarsa")
        if scope not in klaim["scope"].split():
            jejak.catat(request.app, klaim["sub"], "api", f"{request.method} {request.url.path} (403)", False)
            raise ApiError(403, "FORBIDDEN", f"Modul {klaim['sub']} tidak punya scope {scope}")
        jejak.catat(request.app, klaim["sub"], "api", f"{request.method} {request.url.path}")
        return _pemanggil(klaim["sub"], "blueprint")
    return cek


def tanda_tangan(secret, body_bytes):
    return "sha256=" + hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()


def cek_tanda_tangan(secret, body_bytes, header):
    if not secret or not header:
        return False
    return hmac.compare_digest(tanda_tangan(secret, body_bytes), header)
