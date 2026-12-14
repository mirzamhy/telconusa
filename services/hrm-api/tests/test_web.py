"""Tes dashboard web terhadap database uji (supabase/01-06). Jalankan lewat scripts/uji_lokal.py."""
import os
from datetime import date
import re

import pytest
from fastapi.testclient import TestClient

from core import db
from main import create_app
from modules.akun import services as akun
from modules.auth import services as auth
from modules.kinerja import aktivitas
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


def test_password_demo_publik_bila_dinyalakan(client):
    """DEMO_PASSWORD_PUBLIK=1 membuat tombol akun demo mengisi password juga lewat ngrok."""
    client.app.state.cfg["DEMO_PASSWORD_PUBLIK"] = True
    try:
        publik = client.get("/masuk", headers={"host": "contoh.ngrok-free.dev"}).text
    finally:
        client.app.state.cfg["DEMO_PASSWORD_PUBLIK"] = False
    assert 'data-isi-password="' + PW + '"' in publik and "klik untuk masuk" in publik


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


def test_aktivitas_dan_kpi_dari_event_crm(client):
    """Tiket, rating, dan referral dari event CRM tampil di KPI karyawan, profil, dan Kinerja saya per periode gaji."""
    db.satu("""insert into hrm.tugas_tiket (ticket_code, karyawan_id, status, jenis_tiket, city_code, ditugaskan_oleh,
                                           ditugaskan_pada, selesai_pada)
               values ('TKT-UJI-1', 'EMP-0044', 'SELESAI', 'INSTALLATION', 'JKT', 'EMP-0007',
                       '2026-11-10T09:00:00+07:00', '2026-11-10T13:30:00+07:00'),
                      ('TKT-UJI-2', 'EMP-0044', 'DITUGASKAN', null, 'JKT', 'EMP-0007',
                       '2026-11-20T09:00:00+07:00', null)
               on conflict do nothing returning 1""")
    db.satu("""insert into hrm.rating_teknisi (ticket_code, karyawan_id, skor, komentar, dinilai_pada)
               values ('TKT-UJI-1', 'EMP-0044', 4, 'Rapi dan cepat', '2026-11-11T10:00:00+07:00')
               on conflict do nothing returning 1""")
    db.satu("""insert into hrm.pemakaian_referral (event_id, kode, karyawan_id, order_no, customer_code, sku, dipakai_pada)
               values ('evt_uji_ref_1', 'REF-EMP0047', 'EMP-0047', 'ORD-UJI-1', 'CUS-UJI-1', 'FIBER-50',
                       '2026-11-12T10:00:00+07:00')
               on conflict do nothing returning 1""")
    db.satu("""insert into hrm.tugas_tiket (ticket_code, karyawan_id, status, jenis_tiket, city_code, ditugaskan_oleh,
                                           ditugaskan_pada, selesai_pada)
               values ('TKT-UJI-3', 'EMP-0042', 'SELESAI', 'INSTALLATION', 'JKT', 'EMP-0007',
                       '2026-11-18T08:15:00+07:00', '2026-11-18T10:00:00+07:00')
               on conflict do nothing returning 1""")
    db.satu("""insert into hrm.catatan_event (event_id, arah, jenis_event, modul_mitra, payload, status_proses)
               values ('evt_uji_tkt_3', 'MASUK', 'ticket.created', 'CRM',
                       '{"data": {"ticket_code": "TKT-UJI-3", "type": "INSTALLATION",
                                  "install_address": {"address": "Jl. Kemang Raya 10", "city_code": "JKT"}}}', 'DIPROSES')
               on conflict do nothing returning 1""")
    nov = aktivitas.periode(2026, 11)                 # 21 Okt - 20 Nov 2026 = PAY-2026-11
    assert (nov["mulai"].isoformat(), nov["akhir"].isoformat()) == ("2026-10-21", "2026-11-20")
    baris = {r["karyawan_id"]: r for r in aktivitas.ringkasan(nov, date(2026, 11, 24))}
    putri = baris["EMP-0044"]
    assert (putri["ditugaskan"], putri["selesai"], putri["rata_jam"], putri["rata_rating"]) == (2, 1, 4.5, 4.0)
    skor = round(0.7 * 80 + 0.3 * 50, 2)              # rating 4/5 = 80, selesai 1 dari 2 = 50
    assert putri["skor_kpi"] == skor and putri["insentif_tiket"] == 25_000 and putri["teknisi"]
    assert baris["EMP-0047"]["pelanggan"] >= 1 and baris["EMP-0047"]["bonus_referral"] >= 10_000
    assert baris["EMP-0047"]["sales"] and not baris["EMP-0047"]["teknisi"]

    assert masuk(client, "lina").status_code == 303
    html = client.get("/kpi?bulan=2026-11").text
    assert "Putri Ayu Handayani" in html and "4,5 jam" in html and "Rp25.000" in html, html[-3000:]
    assert "Rizky Ananda" in html and "PAY-2026-11" in html
    assert client.get("/kinerja", follow_redirects=False).headers["location"] == "/kpi"
    profil = client.get("/karyawan/EMP-0044?bulan=2026-11").text
    assert "Linimasa November 2026" in profil and "oleh Teguh Saputra" in profil
    assert "TKT-UJI-1" in profil and "Rapi dan cepat" in profil and "masih dikerjakan" in profil
    assert "Pelanggan dari kode referral" in client.get("/karyawan/EMP-0047?bulan=2026-11").text

    assert masuk(client, "rina").status_code == 303
    saya = client.get("/kinerja-saya?bulan=2026-11").text
    assert "Ditugaskan ke Jl. Kemang Raya 10" in saya and "Selesai installation di Jl. Kemang Raya 10" in saya, saya[-3000:]
    assert "Insentif ke slip PAY-2026-11" in saya
    assert client.get("/kpi", follow_redirects=False).status_code in (303, 403)  # karyawan biasa tidak melihat KPI semua
