"""Base URL CRM/SCM/Finance yang dapat diubah dari halaman Koneksi modul (tanpa restart)."""
import logging

import requests

from core import db

MODUL = ("CRM", "SCM", "FINANCE")
BATAS = 5
log = logging.getLogger("hrm.koneksi")


def _pastikan(conn):
    conn.execute("""
        create table if not exists hrm.service_endpoints (
          name text primary key,
          base_url text not null,
          updated_at timestamptz not null default now(),
          updated_by text null)""")


def _rapikan(url):
    value = (url or "").strip().rstrip("/")
    if not (value.startswith("http://") or value.startswith("https://")) or len(value) > 255:
        raise ValueError("URL harus diawali http:// atau https://")
    return value


def _terapkan(cfg, values):
    for modul, url in values.items():
        cfg["BASE_URL"][modul] = url
        cfg["WEBHOOK_URL"][modul] = f"{url}/internal/events"


def muat(cfg):
    try:
        with db.transaksi() as conn:
            _pastikan(conn)
            rows = conn.execute("select name, base_url from hrm.service_endpoints").fetchall()
        _terapkan(cfg, {r["name"]: r["base_url"] for r in rows if r["name"] in MODUL})
    except Exception:
        log.exception("Gagal memuat base URL layanan dari database")


def basis(cfg):
    return {m: cfg["BASE_URL"].get(m) or "" for m in MODUL}


def simpan(cfg, values, aktor):
    bersih = {m: _rapikan(values.get(m) or "") for m in MODUL if (values.get(m) or "").strip()}
    if not bersih:
        raise ValueError("Isi minimal satu URL.")
    with db.transaksi() as conn:
        _pastikan(conn)
        for modul, url in bersih.items():
            conn.execute("""
                insert into hrm.service_endpoints (name, base_url, updated_at, updated_by)
                values (%s, %s, now(), %s)
                on conflict (name) do update set base_url = excluded.base_url,
                       updated_at = now(), updated_by = excluded.updated_by""", (modul, url, aktor))
    _terapkan(cfg, bersih)
    return ", ".join(f"{m}={u}" for m, u in bersih.items())


def _cek(base):
    """Layanan monorepo TelcoNusa memakai /health, layanan blueprint /api/v1/health."""
    r = None
    for path in ("/health", "/api/v1/health"):
        r = requests.get(f"{base.rstrip('/')}{path}", timeout=BATAS, headers={"ngrok-skip-browser-warning": "1"})
        if r.headers.get("ngrok-error-code"):
            return f"tunnel ngrok mereka mati ({r.headers['ngrok-error-code']})"
        if r.status_code == 530:
            return "tunnel Cloudflare mereka mati (HTTP 530)"
        if r.status_code < 300:
            return f"OK ({path})"
    return f"HTTP {r.status_code}"


def uji(cfg):
    hasil = []
    for modul in MODUL:
        base = cfg["BASE_URL"].get(modul)
        if not base:
            hasil.append(f"{modul}: belum diisi")
            continue
        try:
            hasil.append(f"{modul}: {_cek(base)}")
        except Exception as exc:
            hasil.append(f"{modul}: {type(exc).__name__}")
    return " | ".join(hasil)
