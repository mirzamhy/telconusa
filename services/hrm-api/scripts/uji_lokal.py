r"""Jalankan semua tes dengan PostgreSQL sementara (tanpa Docker, tanpa menyentuh Supabase).

    .venv\Scripts\pip install -r requirements-dev.txt
    .venv\Scripts\python scripts\uji_lokal.py            semua tes
    .venv\Scripts\python scripts\uji_lokal.py -k web     argumen diteruskan ke pytest
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver
import psycopg
import tzdata

API = Path(__file__).resolve().parent.parent
SQL = API.parent / "supabase"


def pasang_zona_waktu():
    # Build pgserver untuk Windows tidak membawa data zona waktu, padahal skema memakai
    # 'Asia/Jakarta'. Datanya disalin dari paket tzdata (formatnya sama).
    tujuan = Path(pgserver.__file__).parent / "pginstall" / "share" / "postgresql" / "timezone"
    if not tujuan.exists():
        shutil.copytree(Path(tzdata.__file__).parent / "zoneinfo", tujuan)


def main():
    pasang_zona_waktu()
    data = Path(tempfile.mkdtemp(prefix="hrm_uji_"))
    srv = pgserver.get_server(data, cleanup_mode="stop")
    try:
        dasar = srv.get_uri()
        with psycopg.connect(dasar, autocommit=True) as c:
            c.execute("create database hrm_test")
        uri = dasar.rsplit("/", 1)[0] + "/hrm_test"
        with psycopg.connect(uri, autocommit=True) as c:
            for f in sorted(SQL.glob("0[1-8]_*.sql")):
                c.execute(f.read_text(encoding="utf-8"))
                print("dimuat", f.name, flush=True)
        env = dict(os.environ, TEST_DATABASE_URL=uri)
        hasil = subprocess.run([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]], cwd=API, env=env)
        sys.exit(hasil.returncode)
    finally:
        srv.cleanup()


if __name__ == "__main__":
    main()
