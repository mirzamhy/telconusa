"""Perintah di luar server API.

    py cli.py kirim-event            worker outbox, kirim event tiap 10 detik
    py cli.py kirim-event --sekali   kirim satu batch lalu berhenti
    py cli.py tarik-finance PAY-2026-12
    py cli.py ekspor-openapi openapi.json
    py cli.py buat-akun EMP-0042 rina --peran KARYAWAN
    py cli.py akun-demo              5 akun demo, password dari DEMO_PASSWORD
    py cli.py akun-mitra             akun login untuk aplikasi kelompok lain (monorepo TelcoNusa)
    py cli.py cek-db                 cek koneksi database (dipakai jalankan.ps1 sebelum start)
"""
import argparse
import json
import sys
import time

from core import db
from core.config import muat_config


def cek_db():
    """Satu kali coba sambung ke database dengan batas 10 detik, lalu cetak penyebab yang bisa dipahami."""
    import psycopg
    cfg = muat_config()
    try:
        with psycopg.connect(cfg["DATABASE_URL"], connect_timeout=10) as conn:
            conn.execute("select 1 from hrm.karyawan limit 1")
    except psycopg.errors.UndefinedTable:
        print("Database tersambung, tapi schema hrm belum ada. Jalankan supabase/01 sampai 05 di SQL Editor.")
        return 1
    except psycopg.OperationalError as e:
        teks = str(e)
        if "tenant/user" in teks and "not found" in teks:
            print("Supabase menjawab 'tenant/user not found'. Project Supabase sedang di-pause (free plan pause setelah\n"
                  "7 hari tidak dipakai) atau sudah dihapus, atau DATABASE_URL salah. Buka supabase.com/dashboard,\n"
                  "pilih project, klik Restore, lalu salin ulang alamat Transaction pooler ke DATABASE_URL.")
        elif "password authentication failed" in teks:
            print("Password di DATABASE_URL salah. Karakter khusus harus di-URL-encode (@ jadi %40, # jadi %23).")
        elif "timeout" in teks.lower() or "timed out" in teks.lower():
            print("Database tidak menjawab dalam 10 detik. Jaringan mungkin memblokir port 6543; coba hotspot HP.")
        else:
            print("Database tidak bisa dihubungi: " + teks.strip().splitlines()[-1])
        return 1
    print("Database tersambung.")
    return 0


def main():
    parser = argparse.ArgumentParser(prog="cli.py")
    sub = parser.add_subparsers(dest="perintah", required=True)
    p = sub.add_parser("kirim-event")
    p.add_argument("--sekali", action="store_true")
    p = sub.add_parser("tarik-finance")
    p.add_argument("kode_periode")
    p = sub.add_parser("ekspor-openapi")
    p.add_argument("file")
    p = sub.add_parser("buat-akun")
    p.add_argument("karyawan_id")
    p.add_argument("username")
    p.add_argument("--peran", default="KARYAWAN", help="pisahkan dengan koma, mis. KARYAWAN,STAF_HR")
    sub.add_parser("akun-demo")
    sub.add_parser("cek-db")
    sub.add_parser("akun-mitra")
    args = parser.parse_args()

    if args.perintah == "cek-db":
        sys.exit(cek_db())

    if args.perintah == "ekspor-openapi":
        # Tidak butuh database; konfigurasi palsu cukup untuk membuat skema OpenAPI.
        from main import create_app
        palsu = {"DATABASE_URL": "", "DB_POOL_MAX": 1, "JWT_SECRET": "x" * 32, "JWT_MENIT": 60}
        with open(args.file, "w", encoding="utf8") as f:
            json.dump(create_app(palsu).openapi(), f, indent=2, ensure_ascii=False)
        print(f"OpenAPI ditulis ke {args.file}")
        return

    cfg = muat_config()
    db.buka_pool(cfg["DATABASE_URL"], cfg["DB_POOL_MAX"])
    try:
        if args.perintah == "kirim-event":
            from modules.integrasi.outbox import kirim_batch
            while True:
                print(f"{kirim_batch(cfg)} event terkirim")
                if args.sekali:
                    break
                time.sleep(10)
        elif args.perintah == "tarik-finance":
            from modules.payroll.finance import tarik_komponen_finance
            print(tarik_komponen_finance(cfg, args.kode_periode))
        elif args.perintah == "buat-akun":
            import getpass

            from modules.akun import services as akun
            password = getpass.getpass("Password (minimal 8 karakter): ")
            if len(password) < 8:
                sys.exit("Password minimal 8 karakter")
            peran = [x.strip().upper() for x in args.peran.split(",") if x.strip()]
            akun.buat_akun(args.karyawan_id, args.username, password, peran)
            print(f"Akun {args.username} dibuat dengan peran {', '.join(peran)}")
        elif args.perintah == "akun-demo":
            from modules.akun import services as akun
            password = cfg.get("DEMO_PASSWORD")
            if not password or len(password) < 8:
                sys.exit("Isi DEMO_PASSWORD di .env dulu (minimal 8 karakter)")
            dibuat = akun.buat_akun_demo(password)
            print("Akun demo dibuat: " + (", ".join(dibuat) if dibuat else "tidak ada, semua sudah ada"))
        elif args.perintah == "akun-mitra":
            from modules.akun import services as akun
            password = cfg.get("DEMO_PASSWORD")
            if not password or len(password) < 8:
                sys.exit("Isi DEMO_PASSWORD di .env dulu (minimal 8 karakter)")
            dibuat = akun.buat_akun_mitra(password)
            print("Akun mitra dibuat: " + (", ".join(dibuat) if dibuat else "tidak ada, semua sudah ada"))
    finally:
        db.tutup_pool()


if __name__ == "__main__":
    main()
