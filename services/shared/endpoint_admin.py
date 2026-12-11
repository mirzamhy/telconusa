"""Konfigurasi base URL layanan lain (disimpan di DB tiap layanan, berlaku tanpa restart)."""
from __future__ import annotations

import logging
import time
from typing import Callable

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from shared.auth import require_roles
from shared.config import settings

logger = logging.getLogger("telconusa.endpoints")

ATTR = {"crm": "CRM_API_URL", "hrm": "HRM_API_URL", "scm": "SCM_API_URL", "finance": "FINANCE_API_URL"}
HEALTH = {"hrm": "/api/v1/health"}
DDL = """
create table if not exists service_endpoints (
  name varchar(20) primary key,
  base_url varchar(255) not null,
  updated_at datetime not null default current_timestamp,
  updated_by varchar(40) null
) engine=InnoDB
"""


def normalize(name: str, url: str) -> str:
    value = (url or "").strip().rstrip("/")
    if name not in ATTR:
        raise HTTPException(status_code=422, detail=f"Layanan {name} tidak dikenal")
    if not (value.startswith("http://") or value.startswith("https://")) or len(value) > 255:
        raise HTTPException(status_code=422, detail=f"URL {name} harus diawali http:// atau https://")
    return value


def ensure_table(db: Session) -> None:
    db.execute(text(DDL))
    db.commit()


def load_saved(db: Session) -> dict[str, str]:
    ensure_table(db)
    rows = db.execute(text("select name, base_url from service_endpoints")).all()
    return {row[0]: row[1] for row in rows if row[0] in ATTR}


def apply(values: dict[str, str]) -> None:
    """Terapkan ke settings dan ke tabel rute event yang sudah dibangun saat impor."""
    from shared.events import EVENT_SUBSCRIBERS

    changed = {}
    for name, url in values.items():
        if name in ATTR and url:
            old = getattr(settings, ATTR[name])
            new = url.rstrip("/")
            changed[old.rstrip("/")] = new
            setattr(settings, ATTR[name], new)
    if changed:
        for event_type, targets in EVENT_SUBSCRIBERS.items():
            EVENT_SUBSCRIBERS[event_type] = [changed.get(target.rstrip("/"), target) for target in targets]


def startup_load(session_factory: Callable) -> None:
    """Muat URL tersimpan; gagal tidak boleh menahan service naik."""
    db = session_factory()
    try:
        apply(load_saved(db))
    except Exception:
        logger.exception("Gagal memuat konfigurasi koneksi dari database")
    finally:
        db.close()


def health_path(name: str) -> str:
    return HEALTH.get(name, "/health")


def make_router(get_db: Callable, roles: tuple[str, ...], names: tuple[str, ...]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/settings/endpoints", tags=["settings"])

    @router.get("")
    def read_endpoints(user: dict = Depends(require_roles(*roles)), db: Session = Depends(get_db)):
        ensure_table(db)
        return {"endpoints": {name: getattr(settings, ATTR[name]) for name in names}}

    @router.put("")
    def save_endpoints(
        payload: dict[str, str] = Body(...),
        user: dict = Depends(require_roles(*roles)),
        db: Session = Depends(get_db),
    ):
        unknown = [name for name in payload if name not in names]
        if unknown:
            raise HTTPException(status_code=422, detail=f"Layanan tidak dikenal: {', '.join(unknown)}")
        values = {name: normalize(name, url) for name, url in payload.items()}
        if not values:
            raise HTTPException(status_code=422, detail="Tidak ada URL yang dikirim")
        ensure_table(db)
        for name, url in values.items():
            db.execute(
                text(
                    "insert into service_endpoints (name, base_url, updated_at, updated_by) "
                    "values (:name, :url, now(), :actor) "
                    "on duplicate key update base_url = values(base_url), updated_at = now(), "
                    "updated_by = values(updated_by)"
                ),
                {"name": name, "url": url, "actor": str(user.get("sub") or "")[:40]},
            )
        db.commit()
        apply(values)
        return {"endpoints": {name: getattr(settings, ATTR[name]) for name in names}}

    @router.post("/test")
    def test_endpoint(
        payload: dict[str, str] = Body(...),
        user: dict = Depends(require_roles(*roles)),
    ):
        name = payload.get("name", "")
        if name not in names:
            raise HTTPException(status_code=422, detail=f"Layanan tidak dikenal: {name}")
        url = normalize(name, payload.get("base_url") or getattr(settings, ATTR[name]))
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=3.0, follow_redirects=True) as client:
                response = client.get(f"{url}{health_path(name)}")
            ok = 200 <= response.status_code < 400
            detail = f"HTTP {response.status_code}"
        except Exception as exc:
            ok, detail = False, type(exc).__name__
        return {
            "name": name,
            "url": url,
            "ok": ok,
            "detail": detail,
            "latency_ms": round((time.perf_counter() - started) * 1000),
        }

    return router
