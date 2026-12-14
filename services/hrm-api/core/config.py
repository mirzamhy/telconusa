import os

from dotenv import load_dotenv

MODUL_MITRA = ["CRM", "SCM", "FINANCE"]

# Hak akses tiap modul ke API HRM. Gaji per orang tidak pernah ada di daftar ini.
SCOPE_MODUL = {
    "CRM": ["employees:read", "employees:available", "attendance:read", "approvers:read"],
    "SCM": ["employees:read", "approvers:read"],
    "FINANCE": ["employees:read", "employees:payee", "departments:read", "approvers:read",
                "payroll:read", "payroll:approve"],
}


def muat_config():
    load_dotenv()
    cfg = {
        "DATABASE_URL": os.environ["DATABASE_URL"],
        # Domain ngrok HRM, ditampilkan di halaman Koneksi modul sebagai alamat untuk kelompok lain
        "NGROK_DOMAIN": (os.getenv("NGROK_DOMAIN") or "").strip().removeprefix("https://").rstrip("/") or None,
        # API lokal agen ngrok. Di Docker agennya container terpisah (http://ngrok:4040).
        "NGROK_API_URL": (os.getenv("NGROK_API_URL") or "http://127.0.0.1:4040").rstrip("/"),
        # Alamat publik tetap tanpa ngrok (mis. https://hrm.domain-kalian.id lewat Caddy di VPS).
        # Kalau diisi, halaman Koneksi memakai alamat ini dan tidak membaca agen ngrok.
        "PUBLIC_URL": (os.getenv("PUBLIC_URL") or "").strip().rstrip("/") or None,
        # Tempat HRM berjalan, ditampilkan di halaman Koneksi: "laptop" (default) atau "vps".
        "SERVER_LOKASI": (os.getenv("SERVER_LOKASI") or "laptop").strip().lower(),
        "DB_POOL_MAX": int(os.getenv("DB_POOL_MAX", "5")),
        "JWT_SECRET": os.environ["JWT_SECRET"],
        "JWT_MENIT": int(os.getenv("JWT_MENIT", "60")),
        # Worker outbox ikut berjalan di dalam proses API, jadi cukup menjalankan satu proses.
        "OUTBOX_OTOMATIS": os.getenv("OUTBOX_OTOMATIS", "1") == "1",
        "OUTBOX_JEDA_DETIK": float(os.getenv("OUTBOX_JEDA_DETIK", "10")),
        # Secret yang kami berikan ke tiap kelompok untuk meminta token ke HRM
        "CLIENT_SECRET": {m: os.getenv(f"CLIENT_SECRET_{m}") for m in MODUL_MITRA},
        # Secret HMAC untuk webhook, satu per kelompok, dipakai dua arah
        "WEBHOOK_SECRET": {m: os.getenv(f"WEBHOOK_SECRET_{m}") for m in MODUL_MITRA},
        # Alamat webhook kelompok lain, tujuan event dari HRM
        "WEBHOOK_URL": {m: os.getenv(f"WEBHOOK_URL_{m}") for m in MODUL_MITRA},
        # Alamat API kelompok lain dan secret HRM di sana, untuk memanggil API mereka
        "BASE_URL": {m: os.getenv(f"BASE_URL_{m}") for m in MODUL_MITRA},
        "SECRET_HRM_DI": {m: os.getenv(f"HRM_CLIENT_SECRET_DI_{m}") for m in MODUL_MITRA},
        # Kontrak tiap kelompok: blueprint (POST /api/v1/events, secret per kelompok) atau telconusa
        # (monorepo: POST /internal/events, secret bersama). Kosong = ditebak dari WEBHOOK_URL.
        "KONTRAK": {m: (os.getenv(f"KONTRAK_{m}") or "").strip().lower() or None for m in MODUL_MITRA},
        # Kontrak monorepo TelcoNusa (github.com/mirzamhy/telconusa): satu JWT_SECRET dan satu
        # HMAC_WEBHOOK_SECRET bersama untuk semua kelompok. Kosong = kontrak itu dimatikan.
        "TELCONUSA_JWT_SECRET": os.getenv("TELCONUSA_JWT_SECRET") or None,
        "TELCONUSA_HMAC_SECRET": os.getenv("TELCONUSA_HMAC_SECRET") or None,
        "TELCONUSA_JWT_MENIT": int(os.getenv("TELCONUSA_JWT_MENIT", "480")),
        # Origin web yang boleh memanggil API dari browser, dipisah koma. Kosong = semua (tanpa cookie).
        "CORS_ORIGINS": [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()],
        # Tanggal kerja tetap untuk demo dan tes (YYYY-MM-DD). Kosong = tanggal hari ini.
        "HARI_DEMO": os.getenv("HARI_DEMO") or None,
        # DEMO=1 menampilkan daftar akun demo di halaman masuk.
        "DEMO": os.getenv("DEMO", "0") == "1",
        "DEMO_PASSWORD": os.getenv("DEMO_PASSWORD") or None,
        # DEMO_PASSWORD_PUBLIK=1: tombol akun demo juga mengisi password saat dibuka lewat ngrok.
        "DEMO_PASSWORD_PUBLIK": os.getenv("DEMO_PASSWORD_PUBLIK", "0") == "1",
    }
    if len(cfg["JWT_SECRET"]) < 32:
        raise RuntimeError("JWT_SECRET minimal 32 karakter")
    return cfg
