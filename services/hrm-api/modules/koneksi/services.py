"""Status koneksi HRM ke CRM, SCM, dan Finance untuk halaman Koneksi modul (Admin sistem).

Satu modul dianggap tersambung kalau dua arah jalan:
  HRM -> mereka : server API mereka menjawab, token HRM diterima, webhook event mereka bisa dikirimi.
  mereka -> HRM : mereka sudah meminta token, memanggil API, atau mengirim event ke HRM.
"""
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests

from core import db, jejak
from core.waktu import WIB
from modules.integrasi.klien import HEADER_NGROK
from modules.integrasi.outbox import MODUL, header_tanda_tangan, kontrak, webhook_siap

BATAS_DETIK = 5

# Siapa memakai apa, diringkas dari bagian "Kontrak API dan event" blueprint.
KONTRAK = {
    "CRM": {
        "mereka_panggil": ["GET /employees/{id}", "GET /employees/available", "GET /employees/{id}/approvers",
                           "GET /attendance"],
        "hrm_panggil": ["GET /kpi"],
        "event_keluar": ["employee.hired", "employee.updated", "employee.offboarding", "employee.terminated",
                         "leave.approved"],
        "event_masuk": ["workorder.assigned", "workorder.completed", "ticket.created", "ticket.resolved",
                        "subscription.terminated"],
    },
    "SCM": {
        "mereka_panggil": ["GET /employees/{id}", "GET /employees/{id}/approvers"],
        "hrm_panggil": [],
        "event_keluar": ["employee.hired", "employee.updated", "employee.offboarding", "employee.terminated"],
        "event_masuk": [],
    },
    "FINANCE": {
        "mereka_panggil": ["GET /employees/{id}", "GET /employees/{id}/payee", "GET /departments",
                           "GET /employees/{id}/approvers", "GET /payroll-runs/{id}/summary",
                           "POST /payroll-runs/{id}/approval"],
        "hrm_panggil": ["GET /commissions", "GET /employee-loans", "POST /budgets/check"],
        "event_keluar": ["employee.hired", "employee.updated", "employee.offboarding", "employee.terminated",
                         "payroll.approved"],
        "event_masuk": ["commission.finalized", "payroll.paid"],
    },
}


# Kontrak monorepo TelcoNusa (tracks/hrm.md dan EVENT_SUBSCRIBERS di services/shared/events.py).
KONTRAK_TELCONUSA = {
    "CRM": {
        "mereka_panggil": ["POST /api/v1/auth/login", "GET /api/v1/employees/available",
                           "GET /api/v1/employees/{code}", "GET /api/v1/referrals/{code}"],
        "hrm_panggil": [],
        "event_keluar": ["employee.hired", "employee.terminated"],
        "event_masuk": ["referral.used", "ticket.assigned", "ticket.resolved", "technician.rated"],
    },
    "SCM": {
        "mereka_panggil": ["POST /api/v1/auth/login"],
        "hrm_panggil": [],
        "event_keluar": ["employee.hired", "employee.terminated"],
        "event_masuk": [],
    },
    "FINANCE": {
        "mereka_panggil": ["POST /api/v1/auth/login"],
        "hrm_panggil": [],
        "event_keluar": ["employee.hired", "employee.terminated", "payroll.approved"],
        "event_masuk": ["payroll.paid", "commission.finalized"],
    },
}


def isian_env(cfg, m):
    """Baris .env per modul. Nilainya tidak pernah ditampilkan, hanya terisi atau belum."""
    if kontrak(cfg, m) == "telconusa":
        return [
            ("TELCONUSA_JWT_SECRET", "JWT_SECRET bersama monorepo (token layanan dan login)",
             bool(cfg.get("TELCONUSA_JWT_SECRET"))),
            ("TELCONUSA_HMAC_SECRET", "HMAC_WEBHOOK_SECRET bersama monorepo", bool(cfg.get("TELCONUSA_HMAC_SECRET"))),
            (f"WEBHOOK_URL_{m}", "Alamat mereka + /internal/events", bool(cfg["WEBHOOK_URL"].get(m))),
            (f"BASE_URL_{m}", "Alamat API mereka", bool(cfg["BASE_URL"].get(m))),
        ]
    return [
        (f"CLIENT_SECRET_{m}", "Secret yang HRM berikan ke mereka untuk minta token", bool(cfg["CLIENT_SECRET"].get(m))),
        (f"WEBHOOK_SECRET_{m}", "Secret HMAC event, sama di kedua sisi", bool(cfg["WEBHOOK_SECRET"].get(m))),
        (f"WEBHOOK_URL_{m}", "Alamat webhook mereka, tujuan event HRM", bool(cfg["WEBHOOK_URL"].get(m))),
        (f"BASE_URL_{m}", "Alamat API mereka", bool(cfg["BASE_URL"].get(m))),
        (f"HRM_CLIENT_SECRET_DI_{m}", "Secret milik HRM di API mereka", bool(cfg["SECRET_HRM_DI"].get(m))),
    ]


def _ms(mulai):
    return int((time.perf_counter() - mulai) * 1000)


def _galat_ngrok(resp):
    """Alamat yang dijawab penyedia hosting, bukan server mereka.
    Tunnel ngrok yang mati menjawab dengan header ngrok-error-code (mis. ERR_NGROK_3200);
    alamat Render tanpa layanan menjawab dengan x-render-routing: no-server."""
    if resp.headers.get("ngrok-error-code"):
        return resp.headers["ngrok-error-code"]
    if resp.headers.get("x-render-routing", "").startswith("no-server"):
        return "Render: tidak ada layanan di alamat ini"
    return None


def cek_server(cfg, m):
    """GET /api/v1/health di server mereka. Jawaban apa pun (selain galat ngrok) berarti server hidup."""
    base = (cfg["BASE_URL"].get(m) or "").rstrip("/")
    if not base:
        return {"status": "belum", "teks": "BASE_URL belum diisi"}
    mulai = time.perf_counter()
    jalur = "/health" if kontrak(cfg, m) == "telconusa" else "/api/v1/health"
    try:
        r = requests.get(f"{base}{jalur}", timeout=BATAS_DETIK, headers=HEADER_NGROK)
    except requests.Timeout:
        return {"status": "putus", "teks": f"Tidak menjawab dalam {BATAS_DETIK} detik"}
    except requests.RequestException as e:
        return {"status": "putus", "teks": f"Tidak bisa dihubungi ({e.__class__.__name__})"}
    if _galat_ngrok(r):
        return {"status": "putus", "teks": f"Server mereka tidak aktif ({_galat_ngrok(r)})", "ms": _ms(mulai)}
    if r.status_code >= 500:
        return {"status": "sebagian", "teks": f"Server menjawab HTTP {r.status_code}", "ms": _ms(mulai)}
    teks = "Menjawab" if r.status_code < 300 else f"Menjawab (HTTP {r.status_code} di /health)"
    return {"status": "ok", "teks": teks, "ms": _ms(mulai)}


def cek_token(cfg, m):
    """POST /api/v1/auth/token di server mereka dengan client_id HRM."""
    if kontrak(cfg, m) == "telconusa":
        if cfg.get("TELCONUSA_JWT_SECRET"):
            return {"status": "ok", "teks": "Dibuat sendiri dengan JWT_SECRET bersama"}
        return {"status": "belum", "teks": "TELCONUSA_JWT_SECRET belum diisi"}
    base = (cfg["BASE_URL"].get(m) or "").rstrip("/")
    secret = cfg["SECRET_HRM_DI"].get(m)
    if not base or not secret:
        return {"status": "belum", "teks": "HRM_CLIENT_SECRET_DI belum diisi" if base else "BASE_URL belum diisi"}
    mulai = time.perf_counter()
    try:
        r = requests.post(f"{base}/api/v1/auth/token", timeout=BATAS_DETIK, headers=HEADER_NGROK,
                          json={"grant_type": "client_credentials", "client_id": "HRM", "client_secret": secret})
    except requests.RequestException as e:
        return {"status": "putus", "teks": f"Tidak bisa dihubungi ({e.__class__.__name__})"}
    if _galat_ngrok(r):
        return {"status": "putus", "teks": "Server mereka tidak aktif"}
    if r.status_code < 300:
        try:
            ada_token = bool(r.json().get("access_token"))
        except ValueError:
            ada_token = False
        if ada_token:
            return {"status": "ok", "teks": "Token diterima", "ms": _ms(mulai)}
        return {"status": "sebagian", "teks": "Jawaban tanpa access_token"}
    if r.status_code in (400, 401, 403):
        return {"status": "sebagian", "teks": f"Secret ditolak (HTTP {r.status_code})"}
    return {"status": "sebagian", "teks": f"HTTP {r.status_code}"}


def statistik_event(m):
    """Event keluar ke modul ini (termasuk yang untuk Semua modul) dan event masuk darinya."""
    return db.satu("""
        select count(*) filter (where arah = 'KELUAR' and status_proses = 'MENUNGGU') as menunggu,
               count(*) filter (where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')
                                  and pesan_galat like %(awal)s) as gagal,
               max(diproses_pada) filter (where arah = 'KELUAR' and status_proses = 'TERKIRIM') as terkirim_terakhir,
               max(dibuat_pada) filter (where arah = 'MASUK' and modul_mitra = %(m)s) as masuk_terakhir,
               (array_agg(jenis_event order by dibuat_pada desc) filter (where arah = 'MASUK' and modul_mitra = %(m)s))[1]
                 as jenis_masuk_terakhir,
               (array_agg(pesan_galat order by dibuat_pada desc)
                  filter (where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER') and pesan_galat like %(awal)s))[1]
                 as galat_terakhir
          from hrm.catatan_event
         where modul_mitra in (%(m)s, 'SEMUA')""", {"m": m, "awal": f"%{m}:%"})


def _ringkas(m, server, token, siap_webhook, masuk, tn=False):
    """Satu label untuk kepala kartu."""
    if server["status"] == "belum" and not siap_webhook and not masuk:
        return ("", "Belum diatur")
    if server["status"] == "putus":
        return ("bad", "Tidak terjangkau")
    keluar_ok = server["status"] == "ok" and token["status"] in ("ok",) and siap_webhook
    if m == "SCM" or tn:
        # HRM tidak memanggil API mereka, jadi cukup server hidup dan webhook siap.
        keluar_ok = server["status"] == "ok" and siap_webhook
    if keluar_ok and masuk:
        return ("ok", "Tersambung dua arah")
    if keluar_ok:
        return ("info", "HRM bisa menghubungi")
    return ("warn", "Sebagian")


def status_modul(app):
    cfg = app.state.cfg
    with ThreadPoolExecutor(max_workers=6) as ex:
        server = {m: ex.submit(cek_server, cfg, m) for m in MODUL}
        token = {m: ex.submit(cek_token, cfg, m) for m in MODUL}
        server = {m: f.result() for m, f in server.items()}
        token = {m: f.result() for m, f in token.items()}

    hasil = []
    for m in MODUL:
        j = jejak.ambil(app, m)
        ev = statistik_event(m)
        masuk_berhasil = any(x.get("berhasil") for x in j.values()) or bool(ev["masuk_terakhir"])
        siap = webhook_siap(cfg, m)
        tn = kontrak(cfg, m) == "telconusa"
        hasil.append({
            "kontrak_nama": "Monorepo TelcoNusa" if tn else "Blueprint", "telconusa": tn,
            "modul": m, "server": server[m], "token": token[m], "webhook_siap": siap,
            "webhook_url": cfg["WEBHOOK_URL"].get(m), "base_url": cfg["BASE_URL"].get(m),
            "env": isian_env(cfg, m), "jejak": j, "event": ev,
            "kontrak": KONTRAK_TELCONUSA[m] if tn else KONTRAK[m],
            "ringkas": _ringkas(m, server[m], token[m], siap, masuk_berhasil, tn),
        })
    return hasil


def alamat_publik(cfg):
    """Alamat publik HRM. PUBLIC_URL (domain tetap di VPS) dipakai apa adanya; selain itu alamat ngrok
    yang sedang aktif, dibaca dari API lokal agen ngrok (NGROK_API_URL)."""
    vps = cfg.get("SERVER_LOKASI") == "vps"
    if cfg.get("PUBLIC_URL"):
        return {"url": cfg["PUBLIC_URL"], "aktif": True, "vps": vps, "lewat": "domain"}
    try:
        r = requests.get(f"{cfg.get('NGROK_API_URL') or 'http://127.0.0.1:4040'}/api/tunnels", timeout=1)
        for t in r.json().get("tunnels", []):
            if t.get("public_url", "").startswith("https://"):
                return {"url": t["public_url"], "aktif": True, "vps": vps, "lewat": "ngrok"}
    except (requests.RequestException, ValueError):
        pass
    domain = cfg.get("NGROK_DOMAIN")
    return {"url": f"https://{domain}" if domain else None, "aktif": False, "vps": vps, "lewat": "ngrok"}


def kirim_event_uji(cfg, m):
    """Kirim event hrm.ping bertanda tangan ke webhook mereka, langsung (tidak lewat outbox).
    Dipakai untuk memastikan alamat webhook dan WEBHOOK_SECRET sudah sama di kedua sisi."""
    if not webhook_siap(cfg, m):
        rahasia = "TELCONUSA_HMAC_SECRET" if kontrak(cfg, m) == "telconusa" else f"WEBHOOK_SECRET_{m}"
        return f"Webhook {m} belum diatur. Isi WEBHOOK_URL_{m} dan {rahasia} di .env."
    event_id = "evt_uji_" + uuid.uuid4().hex[:16]
    body = json.dumps({
        "event_id": event_id, "event_type": "hrm.ping", "version": 1,
        "occurred_at": datetime.now(WIB).isoformat(timespec="seconds"), "source": "hrm",
        "correlation_id": event_id, "data": {"message": "Uji koneksi webhook dari HRM. Boleh diabaikan."},
    }, separators=(",", ":")).encode()
    mulai = time.perf_counter()
    try:
        r = requests.post(cfg["WEBHOOK_URL"][m], data=body, timeout=BATAS_DETIK, headers={
            **HEADER_NGROK, "Content-Type": "application/json", "X-Event-Source": "HRM",
            **header_tanda_tangan(cfg, m, body), "X-Correlation-Id": event_id})
    except requests.RequestException as e:
        return f"Webhook {m} tidak bisa dihubungi ({e.__class__.__name__})."
    if _galat_ngrok(r):
        return f"Server webhook {m} tidak aktif ({_galat_ngrok(r)})."
    if r.status_code < 300:
        return f"Webhook {m} menerima event uji (HTTP {r.status_code}, {_ms(mulai)} ms)."
    if r.status_code == 401:
        rahasia = "TELCONUSA_HMAC_SECRET" if kontrak(cfg, m) == "telconusa" else f"WEBHOOK_SECRET_{m}"
        return f"{m} menolak tanda tangan (HTTP 401). {rahasia} belum sama di kedua sisi."
    if r.status_code == 404:
        akhir = "/internal/events" if kontrak(cfg, m) == "telconusa" else "/api/v1/events"
        return f"{m} menjawab HTTP 404. Cek WEBHOOK_URL_{m}, harus berakhiran {akhir}."
    if r.status_code in (400, 422):
        return (f"Webhook {m} sampai dan tanda tangan lolos, tapi event uji ditolak (HTTP {r.status_code}). "
                "Wajar kalau mereka menolak event_type yang tidak dikenal.")
    return f"{m} menjawab HTTP {r.status_code}."
