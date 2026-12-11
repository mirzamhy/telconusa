"""Tes dashboard web terhadap database uji (supabase/01-06). Jalankan lewat scripts/uji_lokal.py."""
import os
import re

import pytest
from fastapi.testclient import TestClient

from core import db
from main import create_app
from modules.akun import services as akun
from modules.auth import services as auth
from web import menu

PW = "demo-rahasia-123"
DEMO = ["rina", "teguh", "lina", "dimas", "sari"]


@pytest.fixture(scope="module")
def client():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL belum diisi")
    cfg = {"DATABASE_URL": dsn, "DB_POOL_MAX": 2, "JWT_SECRET": "w" * 40, "JWT_MENIT": 60,
           "CLIENT_SECRET": {"CRM": "rahasia-crm"}, "WEBHOOK_SECRET": {}, "WEBHOOK_URL": {},
           "BASE_URL": {}, "SECRET_HRM_DI": {}, "HARI_DEMO": "2026-11-24", "DEMO": True,
           "DEMO_PASSWORD": PW}
    with TestClient(create_app(cfg)) as c:
        akun.buat_akun_demo(PW)
        yield c


def csrf(c, url="/masuk"):
    return re.search(r'name="csrf" value="([^"]+)"', c.get(url).text).group(1)


def masuk(c, username, password=PW, lanjut="/"):
    c.cookies.clear()
    token = csrf(c)
    return c.post("/masuk", data={"username": username, "password": password, "csrf": token,
                                  "lanjut": lanjut}, follow_redirects=False)


def test_login_benar(client):
    r = masuk(client, "rina")
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.cookies.get("hrm_sesi")


def test_password_demo_hanya_untuk_localhost(client):
    """Tombol akun demo mengisi password hanya bila dashboard dibuka di laptop sendiri, bukan lewat ngrok."""
    lokal = client.get("/masuk", headers={"host": "localhost:8002"}).text
    publik = client.get("/masuk", headers={"host": "contoh.ngrok-free.dev"}).text
    assert f'data-isi-password="{PW}"' in lokal and "klik untuk masuk" in lokal
    assert "data-isi-password" not in publik and PW not in publik
    assert 'data-isi-username="sari"' in publik


def test_login_salah_pesannya_sama(client):
    r1 = masuk(client, "rina", "salah-sekali")
    r2 = masuk(client, "tidak-ada", "salah-sekali")
    assert r1.status_code == r2.status_code == 400
    assert "Username atau password salah." in r1.text and "Username atau password salah." in r2.text


def test_login_ditahan_setelah_lima_gagal(client):
    for _ in range(5):
        masuk(client, "teguh", "salah-sekali")
    r = masuk(client, "teguh")
    assert r.status_code == 400 and "Terlalu banyak percobaan" in r.text
    client.app.state.pembatas_login.reset("teguh")


def test_tanpa_sesi_dialihkan_ke_masuk(client):
    client.cookies.clear()
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/masuk?lanjut=/"


def test_lanjut_hanya_ke_alamat_sendiri(client):
    r = masuk(client, "rina", lanjut="//contoh.com")
    assert r.headers["location"] == "/"


def test_galat_api_json_web_html(client):
    r = client.get("/api/v1/tidak-ada")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    masuk(client, "rina")
    r = client.get("/tidak-ada")
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]
    assert "Halaman tidak ditemukan" in r.text


def test_post_tanpa_csrf_ditolak(client):
    masuk(client, "rina")
    r = client.post("/keluar", data={}, follow_redirects=False)
    assert r.status_code == 400


def test_keluar(client):
    masuk(client, "rina")
    r = client.post("/keluar", data={"csrf": csrf(client)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/masuk"
    assert client.get("/", follow_redirects=False).status_code == 303


def test_token_api_tidak_bisa_jadi_sesi_dan_sebaliknya(client):
    r = client.post("/api/v1/auth/token", json={"grant_type": "client_credentials", "client_id": "CRM",
                                                 "client_secret": "rahasia-crm"})
    token_api = r.json()["access_token"]
    client.cookies.clear()
    client.cookies.set("hrm_sesi", token_api)
    assert client.get("/", follow_redirects=False).status_code == 303

    masuk(client, "rina")
    token_web = client.cookies.get("hrm_sesi")
    r = client.get("/api/v1/departments", headers={"Authorization": "Bearer " + token_web})
    assert r.status_code == 401


def test_beranda_tiap_peran(client):
    harapan = {"rina": "Absen hari ini", "teguh": "Menunggu keputusan Anda", "lina": "Beranda SDM",
               "dimas": "Tahap periode", "sari": "Integrasi modul"}
    for u, teks in harapan.items():
        masuk(client, u)
        r = client.get("/")
        assert r.status_code == 200, u
        assert teks in r.text, u


def test_beranda_kosong_tetap_tampil(client):
    if not akun.karyawan_punya_akun("EMP-0001"):
        akun.buat_akun("EMP-0001", "hendra", PW, ["KARYAWAN"])
    masuk(client, "hendra")
    r = client.get("/")
    assert r.status_code == 200
    assert "Belum ada pengajuan" in r.text and "Belum ada jadwal" in r.text


def test_dua_peran_melihat_gabungan_menu(client):
    masuk(client, "teguh")
    html = client.get("/").text
    assert 'href="/absensi-saya"' in html and 'href="/persetujuan"' in html


@pytest.mark.parametrize("username", DEMO)
def test_menu_dan_akses_sesuai_peran(client, username):
    masuk(client, username)
    p = auth.pengguna_demo([username])[0]
    boleh = {m.url for m in menu.menu_untuk(p.peran)}
    html = client.get("/koneksi" if menu.beranda_untuk(p.peran) == "koneksi" else "/").text
    nav = re.search(r'<nav class="nav" id="nav">(.*?)</nav>', html, re.S).group(1)
    assert set(re.findall(r'href="([^"]+)"', nav)) == boleh
    for m in menu.MENU:
        r = client.get(m.url, follow_redirects=False)
        assert r.status_code == (200 if m.url in boleh else 403), (username, m.url)


def test_staf_hr_membuat_akun(client):
    masuk(client, "lina")
    r = client.post("/akun", data={"karyawan_id": "EMP-0004", "username": "maya", "password": "maya-rahasia-1",
                                   "peran": ["KARYAWAN"], "csrf": csrf(client, "/akun")}, follow_redirects=False)
    assert r.status_code == 303
    assert masuk(client, "maya", "maya-rahasia-1").status_code == 303


def test_buat_akun_tanpa_csrf_ditolak(client):
    masuk(client, "lina")
    r = client.post("/akun", data={"karyawan_id": "EMP-0005", "username": "fajar", "password": "fajar-rahasia",
                                   "peran": ["KARYAWAN"]}, follow_redirects=False)
    assert r.status_code == 400


def test_tidak_bisa_mencabut_akses_akun_sendiri(client):
    masuk(client, "lina")
    pid = auth.pengguna_demo(["lina"])[0].pengguna_id
    r = client.post(f"/akun/{pid}/peran", data={"peran": ["KARYAWAN"], "csrf": csrf(client, "/akun")})
    assert r.status_code == 400 and "tidak bisa mencabut" in r.text


def test_akun_nonaktif_langsung_tertolak(client):
    masuk(client, "rina")
    sesi_rina = client.cookies.get("hrm_sesi")
    masuk(client, "sari")
    pid = auth.pengguna_demo(["rina"])[0].pengguna_id
    r = client.post(f"/akun/{pid}/status", data={"aktif": "0", "csrf": csrf(client, "/akun")},
                    follow_redirects=False)
    assert r.status_code == 303
    client.cookies.clear()
    client.cookies.set("hrm_sesi", sesi_rina)
    assert client.get("/", follow_redirects=False).status_code == 303
    akun.ubah_status(pid, True)


def test_integrasi_saring_dan_kirim_ulang(client):
    db.satu("""insert into hrm.catatan_event (event_id, arah, jenis_event, modul_mitra, payload, status_proses, jumlah_percobaan)
               values ('uji-gagal-1', 'KELUAR', 'employee.hired', 'SCM', '{}', 'DEAD_LETTER', 4)
               on conflict do nothing returning 1""")
    masuk(client, "sari")
    r = client.get("/integrasi?f=gagal")
    assert r.status_code == 200 and "employee.hired" in r.text and "Kirim ulang yang gagal" in r.text
    r = client.post("/integrasi/kirim-ulang", data={"csrf": csrf(client, "/integrasi")}, follow_redirects=False)
    assert r.status_code == 303
    assert db.satu("select status_proses from hrm.catatan_event where event_id = 'uji-gagal-1'")["status_proses"] == "MENUNGGU"


def test_tes_koneksi_alamat_tidak_404(client):
    """/koneksi/alamat/uji tidak boleh tertangkap route /koneksi/{m}/uji."""
    masuk(client, "sari")
    r = client.post("/koneksi/alamat/uji", data={"csrf": csrf(client, "/koneksi")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/koneksi")
