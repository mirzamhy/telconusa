import logging
import uuid

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import errors as pg
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


def _galat(request, status, code, message, details=None):
    # Format galat sesuai blueprint: {"error": {code, message, details, correlation_id}}
    body = {"error": {"code": code, "message": message, "details": details or {},
                      "correlation_id": getattr(request.state, "correlation_id", None)}}
    return JSONResponse(status_code=status, content=body)


def _web(request):
    """Path di luar /api dijawab halaman HTML kalau dashboard web terpasang."""
    return not request.url.path.startswith("/api") and hasattr(request.app.state, "halaman_galat")


def pasang_penanganan(app: FastAPI):
    @app.middleware("http")
    async def correlation_id(request: Request, call_next):
        request.state.correlation_id = request.headers.get("X-Correlation-Id") or "HRM-" + uuid.uuid4().hex[:12]
        resp = await call_next(request)
        resp.headers["X-Correlation-Id"] = request.state.correlation_id
        return resp

    @app.exception_handler(ApiError)
    async def galat_api(request, e: ApiError):
        return _galat(request, e.status, e.code, e.message, e.details)

    @app.exception_handler(RequestValidationError)
    async def galat_validasi(request, e: RequestValidationError):
        rincian = [{"field": ".".join(str(x) for x in err["loc"] if x != "body"), "message": err["msg"]}
                   for err in e.errors()]
        return _galat(request, 422, "VALIDATION_FAILED", "Data yang dikirim tidak sesuai format",
                      {"errors": rincian})

    @app.exception_handler(pg.CheckViolation)
    async def galat_aturan(request, e: pg.CheckViolation):
        # Constraint CHECK di tabel = data salah (422).
        # Error dari trigger (tanpa nama constraint) = bentrok status atau pemisahan tugas (409).
        if e.diag.constraint_name:
            return _galat(request, 422, "VALIDATION_FAILED", e.diag.message_primary,
                          {"constraint": e.diag.constraint_name})
        return _galat(request, 409, "BUSINESS_RULE_VIOLATION", e.diag.message_primary)

    @app.exception_handler(pg.UniqueViolation)
    async def galat_duplikat(request, e: pg.UniqueViolation):
        return _galat(request, 409, "DUPLICATE", "Data sudah ada", {"constraint": e.diag.constraint_name})

    @app.exception_handler(pg.ForeignKeyViolation)
    async def galat_referensi(request, e: pg.ForeignKeyViolation):
        return _galat(request, 422, "INVALID_REFERENCE", "Data yang dirujuk tidak ada",
                      {"constraint": e.diag.constraint_name})

    @app.exception_handler(StarletteHTTPException)
    async def galat_http(request, e: StarletteHTTPException):
        if _web(request):
            pesan = e.detail if e.status_code == 400 else None
            return request.app.state.halaman_galat(request, e.status_code, pesan)
        kode = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(e.status_code, "HTTP_ERROR")
        return _galat(request, e.status_code, kode, str(e.detail))

    @app.exception_handler(Exception)
    async def galat_server(request, e: Exception):
        log.exception("Galat tidak tertangani")
        if _web(request):
            db_mati = isinstance(e, (psycopg.OperationalError, PoolTimeout))
            pesan = "Database sedang tidak bisa dihubungi. Coba lagi sebentar lagi." if db_mati else None
            return request.app.state.halaman_galat(request, 500, pesan)
        return _galat(request, 500, "INTERNAL_ERROR", "Terjadi gangguan di server HRM")


# ---------- Aturan bisnis dashboard ----------

class GagalPutus(Exception):
    """Keputusan ditolak karena aturan bisnis. Pesannya ditampilkan ke pengguna apa adanya."""
