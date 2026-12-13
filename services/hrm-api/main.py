"""Titik masuk aplikasi: API integrasi (/api/v1) dan dashboard web dalam satu FastAPI.

Jalankan dengan: uvicorn main:create_app --factory --port 5000 (atau jalankan.ps1)
"""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool

from core import db
from core.config import muat_config
from core.errors import pasang_penanganan

DESKRIPSI = """
API modul HRM PT TelkoNusa Digital untuk kelompok CRM, SCM, dan Finance.

1. Minta token di `POST /api/v1/auth/token` dengan client_id dan client_secret dari kelompok HRM.
2. Kirim token di header `Authorization: Bearer <token>`.
3. Event dikirim ke `POST /api/v1/events` dengan header `X-Event-Source` dan `X-Signature`.

Waktu memakai ISO 8601 +07:00, uang dalam rupiah bulat.
"""


log = logging.getLogger(__name__)


async def jalankan_outbox(cfg):
    """Kirim event yang menunggu setiap beberapa detik, selama API menyala."""
    from modules.integrasi.outbox import kirim_batch
    while True:
        try:
            n = await run_in_threadpool(kirim_batch, cfg)
            if n:
                log.info("%s event terkirim", n)
        except Exception:
            # Satu putaran gagal (misalnya database sedang sibuk) tidak boleh mematikan worker.
            log.exception("Putaran outbox gagal, dicoba lagi nanti")
        await asyncio.sleep(cfg.get("OUTBOX_JEDA_DETIK", 10))


# Alamat publik web kelompok lain: tunnel ngrok/Cloudflare, atau VPS dengan domain *.sslip.io / *.nip.io.
# Domain sendiri (mis. https://crm.kelompok3.id) ditambahkan lewat CORS_ORIGINS.
ORIGIN_NGROK = (r"https://[a-z0-9.-]+\.(ngrok-free\.(app|dev)|ngrok\.(app|dev|io)|trycloudflare\.com"
                r"|sslip\.io|nip\.io)")


def create_app(cfg=None):
    cfg = cfg or muat_config()
    logging.basicConfig(level=logging.INFO)

    @asynccontextmanager
    async def lifespan(app):
        db.buka_pool(cfg["DATABASE_URL"], cfg["DB_POOL_MAX"])
        from modules.koneksi import alamat
        await asyncio.to_thread(alamat.muat, cfg)
        tugas = asyncio.create_task(jalankan_outbox(cfg)) if cfg.get("OUTBOX_OTOMATIS") else None
        yield
        if tugas:
            tugas.cancel()
            with suppress(asyncio.CancelledError):
                await tugas
        db.tutup_pool()

    app = FastAPI(title="API HRM TelkoNusa", version="1.0.0", description=DESKRIPSI, lifespan=lifespan,
                  docs_url="/docs", openapi_url="/openapi.json")
    app.state.cfg = cfg
    app.state.jejak = {}
    pasang_penanganan(app)

    # Web kelompok lain (crm-web, scm-web, finance-web di monorepo TelcoNusa) memanggil login HRM langsung
    # dari browser dengan token Bearer. Cookie tidak diizinkan lintas origin, jadi sesi dashboard tetap aman.
    from fastapi.middleware.cors import CORSMiddleware
    # Web kelompok lain yang dibuka lewat ngrok (https://xxx.ngrok-free.app/.dev) juga diterima walau
    # CORS_ORIGINS hanya berisi localhost, karena alamat ngrok tiap tim berbeda dan bisa berganti.
    origins = cfg.get("CORS_ORIGINS") or ["*"]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                       allow_origin_regex=None if origins == ["*"] else ORIGIN_NGROK,
                       allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type", "X-Correlation-Id", "ngrok-skip-browser-warning"])

    from integrasi_api.router import router as api_v1

    app.include_router(api_v1)

    from integrasi_api.telconusa import router as telconusa
    app.include_router(telconusa)

    from web import pasang_web
    pasang_web(app)
    return app
