"""POST /api/v1/auth/token: kelompok lain menukar client_id + client_secret dengan JWT."""
import hmac
import time

import jwt
from fastapi import APIRouter, Request
from fastapi.security import HTTPBearer

from core import jejak
from core.config import SCOPE_MODUL
from core.errors import ApiError
from integrasi_api.schemas import Galat, TokenRequest, TokenResponse

router = APIRouter(tags=["Token"])
bearer = HTTPBearer(auto_error=False)


@router.post("/auth/token", response_model=TokenResponse, responses={401: {"model": Galat}})
def buat_token(body: TokenRequest, request: Request):
    """Client credentials: kelompok lain menukar client_id + client_secret dengan JWT."""
    client_id = body.client_id.upper()
    secret = request.app.state.cfg["CLIENT_SECRET"].get(client_id)
    if not secret or not hmac.compare_digest(secret, body.client_secret):
        if client_id in SCOPE_MODUL:
            jejak.catat(request.app, client_id, "token",
                        "client_secret HRM belum diisi di .env" if not secret else "client_secret salah", False)
        raise ApiError(401, "INVALID_CLIENT", "client_id atau client_secret salah")

    sekarang = int(time.time())
    detik = request.app.state.cfg["JWT_MENIT"] * 60
    scope = " ".join(SCOPE_MODUL[client_id])
    jejak.catat(request.app, client_id, "token", "token diberikan")
    token = jwt.encode(
        {"iss": "hrm", "sub": client_id, "scope": scope, "iat": sekarang, "exp": sekarang + detik},
        request.app.state.cfg["JWT_SECRET"], algorithm="HS256")
    return TokenResponse(access_token=token, expires_in=detik, scope=scope)
