"""Worker outbox: mengirim event dari hrm.catatan_event ke webhook kelompok lain."""
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta

import requests

from core import db
from core.keamanan import tanda_tangan
from modules.integrasi.klien import HEADER_NGROK

log = logging.getLogger(__name__)

JEDA_ULANG = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15)]


MODUL = ["CRM", "SCM", "FINANCE"]


def kontrak(cfg, modul):
    """'telconusa' untuk kelompok di monorepo TelcoNusa, selain itu 'blueprint'."""
    pilihan = (cfg.get("KONTRAK") or {}).get(modul)
    if pilihan in ("telconusa", "blueprint"):
        return pilihan
    url = (cfg["WEBHOOK_URL"].get(modul) or "").rstrip("/")
    return "telconusa" if url.endswith("/internal/events") else "blueprint"


def secret_webhook(cfg, modul):
    if kontrak(cfg, modul) == "telconusa":
        return cfg.get("TELCONUSA_HMAC_SECRET")
    return cfg["WEBHOOK_SECRET"].get(modul)


def header_tanda_tangan(cfg, modul, body):
    secret = secret_webhook(cfg, modul)
    if kontrak(cfg, modul) == "telconusa":
        return {"X-TelcoNusa-Signature": hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()}
    return {"X-Signature": tanda_tangan(secret, body)}


def webhook_siap(cfg, modul):
    """Event baru bisa dikirim kalau alamat webhook dan secret HMAC-nya sudah diisi."""
    return bool(cfg["WEBHOOK_URL"].get(modul) and secret_webhook(cfg, modul))


def tujuan_event(modul_mitra):
    return MODUL if modul_mitra == "SEMUA" else [modul_mitra]


def kirim_satu(event, cfg):
    """Kirim ke semua tujuan. Penerima wajib mengabaikan event_id yang sudah pernah diterima,
    jadi kalau satu tujuan gagal, mengirim ulang ke semua tujuan tetap aman.
    Tujuan yang webhook-nya belum diatur dihitung gagal, supaya event tidak tercatat terkirim
    padahal belum sampai."""
    body = json.dumps(event["payload"], separators=(",", ":")).encode()
    galat = []
    for modul in tujuan_event(event["modul_mitra"]):
        if not webhook_siap(cfg, modul):
            galat.append(f"{modul}: webhook belum diatur")
            continue
        try:
            resp = requests.post(cfg["WEBHOOK_URL"][modul], data=body, timeout=10, headers={
                **HEADER_NGROK,
                "Content-Type": "application/json",
                "X-Event-Source": "HRM",
                **header_tanda_tangan(cfg, modul, body),
                "X-Correlation-Id": event["correlation_id"] or event["event_id"],
            })
            if resp.status_code >= 300:
                galat.append(f"{modul}: HTTP {resp.status_code}")
        except requests.RequestException as e:
            galat.append(f"{modul}: {e.__class__.__name__}")
    return galat


def kirim_batch(cfg, batas=20):
    # Event untuk modul yang webhook-nya belum diatur tetap MENUNGGU (tidak dihitung percobaan),
    # dan langsung terkirim begitu alamat dan secret-nya diisi lalu API dinyalakan ulang.
    siap = [m for m in MODUL if webhook_siap(cfg, m)]
    if not siap:
        return 0
    terkirim = 0
    with db.transaksi() as conn:
        # skip locked supaya dua worker tidak mengirim event yang sama
        events = conn.execute("""
            select * from hrm.catatan_event
             where arah = 'KELUAR' and status_proses in ('MENUNGGU','GAGAL')
               and modul_mitra = any(%s)
               and coalesce(coba_lagi_pada, now()) <= now()
             order by dibuat_pada
             limit %s
             for update skip locked""", (siap + ["SEMUA"], batas)).fetchall()

        for ev in events:
            galat = kirim_satu(ev, cfg)
            sekarang = datetime.now().astimezone()
            if not galat:
                conn.execute("""update hrm.catatan_event
                                   set status_proses = 'TERKIRIM', diproses_pada = %s, pesan_galat = null
                                 where event_id = %s""", (sekarang, ev["event_id"]))
                terkirim += 1
                continue
            percobaan = ev["jumlah_percobaan"] + 1
            habis = percobaan > len(JEDA_ULANG)
            conn.execute("""update hrm.catatan_event
                               set status_proses = %s, jumlah_percobaan = %s,
                                   coba_lagi_pada = %s, pesan_galat = %s
                             where event_id = %s""",
                         ("DEAD_LETTER" if habis else "GAGAL", percobaan,
                          None if habis else sekarang + JEDA_ULANG[percobaan - 1],
                          "; ".join(galat), ev["event_id"]))
            log.warning("Event %s gagal (%s): %s", ev["event_id"], percobaan, galat)
    return terkirim
