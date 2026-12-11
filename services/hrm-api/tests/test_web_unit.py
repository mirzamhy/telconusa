"""Tes bagian web yang tidak butuh database."""
import jwt

from core import sesi

KUNCI = "k" * 40


def test_hash_scrypt_lama_tetap_bisa_masuk_lalu_diganti_argon2():
    import hashlib
    salt = bytes(16)
    h = hashlib.scrypt(b"lama123", salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    lama = f"scrypt${2 ** 14}$8$1${salt.hex()}${h.hex()}"
    assert sesi.cek_password("lama123", lama)
    assert not sesi.cek_password("salah", lama)
    assert sesi.perlu_hash_ulang(lama)
    baru = sesi.hash_password("lama123")
    assert baru.startswith("$argon2") and not sesi.perlu_hash_ulang(baru)


def test_username_tidak_ada_tetap_dihitung():
    assert not sesi.cek_password("apa saja", None)
    assert not sesi.cek_password("x" * 2000, sesi.hash_password("x" * 2000))


def test_hash_password_bisa_dicek():
    h = sesi.hash_password("rahasia123")
    assert h.startswith("$argon2id$")
    assert sesi.cek_password("rahasia123", h)
    assert not sesi.cek_password("salah", h)
    assert not sesi.cek_password("apa saja", "bukan-hash")


def test_hash_beda_tiap_kali():
    assert sesi.hash_password("sama") != sesi.hash_password("sama")


def test_token_sesi_bolak_balik():
    t = sesi.buat_token_sesi(7, KUNCI)
    assert sesi.baca_token_sesi(t, KUNCI) == 7
    assert sesi.baca_token_sesi(t, "x" * 40) is None
    assert sesi.baca_token_sesi("bukan-token", KUNCI) is None


def test_token_sesi_kedaluwarsa():
    t = sesi.buat_token_sesi(7, KUNCI, sekarang=1000)
    assert sesi.baca_token_sesi(t, KUNCI) is None


def test_token_api_tidak_bisa_jadi_sesi():
    api = jwt.encode({"iss": "hrm", "sub": "CRM", "scope": "employees:read", "exp": 9999999999},
                     KUNCI, algorithm="HS256")
    assert sesi.baca_token_sesi(api, KUNCI) is None


def test_pembatas_menahan_setelah_lima_gagal():
    b = sesi.PembatasLogin()
    for i in range(4):
        b.catat_gagal("rina", sekarang=100 + i)
    assert b.boleh("rina", sekarang=104)
    b.catat_gagal("rina", sekarang=105)
    assert not b.boleh("rina", sekarang=106)
    assert b.boleh("rina", sekarang=106 + 600)
    assert b.boleh("teguh", sekarang=106)


def test_pembatas_hanya_menghitung_sepuluh_menit_terakhir():
    b = sesi.PembatasLogin()
    for i in range(5):
        b.catat_gagal("rina", sekarang=i * 200)
    assert b.boleh("rina", sekarang=1000)


from web import menu

SEMUA_PERAN = ["KARYAWAN", "ATASAN", "STAF_HR", "STAF_PAYROLL", "MANAJER_HR", "ADMIN_SISTEM"]


def kunci(peran):
    return [m.kunci for m in menu.menu_untuk(frozenset(peran))]


def test_menu_karyawan():
    assert kunci({"KARYAWAN"}) == ["beranda", "absen", "jadwal", "cuti_saya", "slip", "kinerja_saya"]


def test_menu_dua_peran_digabung():
    k = kunci({"KARYAWAN", "ATASAN"})
    assert "absen" in k and "persetujuan" in k and "tim" in k
    assert k.count("beranda") == 1


def test_beranda_mengikuti_prioritas():
    assert menu.beranda_untuk(frozenset({"KARYAWAN", "ATASAN"})) == "atasan"
    assert menu.beranda_untuk(frozenset({"KARYAWAN", "MANAJER_HR"})) == "manajer_hr"
    assert menu.beranda_untuk(frozenset({"ADMIN_SISTEM"})) == "koneksi"
    assert menu.beranda_untuk(frozenset()) is None


def test_url_dan_kunci_menu_unik():
    assert len({m.url for m in menu.MENU}) == len(menu.MENU)
    assert len({m.kunci for m in menu.MENU}) == len(menu.MENU)


def test_tab_hp_hanya_berisi_menu_yang_boleh():
    for p in SEMUA_PERAN:
        peran = frozenset({p})
        boleh = set(kunci(peran))
        assert {m.kunci for m in menu.tab_hp(peran)} <= boleh


def test_grup_menu_urut():
    grup = [g for g, _ in menu.grup_menu(frozenset({"KARYAWAN", "STAF_HR"}))]
    assert grup == ["", "Saya", "Kelola", "Sistem"]


from datetime import date, datetime, time, timezone
from decimal import Decimal

from web import tampilan


def test_format_indonesia():
    assert tampilan.rupiah(6432209) == "Rp6.432.209"
    assert tampilan.rupiah(-327906) == "−Rp327.906"
    assert tampilan.angka(Decimal("4.00")) == "4"
    assert tampilan.angka(Decimal("1.5")) == "1,5"
    assert tampilan.tgl(date(2026, 11, 24)) == "24 Nov"
    assert tampilan.tgl_panjang(date(2026, 11, 24)) == "Selasa, 24 November 2026"
    assert tampilan.jam(time(8, 0)) == "08.00"
    assert tampilan.jam(datetime(2026, 11, 24, 0, 52, tzinfo=timezone.utc)) == "07.52"
    assert tampilan.hari_singkat(date(2026, 11, 24)) == "Sel"
    assert tampilan.inisial("Rina Marlina") == "RM"
    assert tampilan.inisial("Hendra") == "H"


def test_status_dan_ikon():
    assert tampilan.status("DISETUJUI") == ("ok", "Disetujui")
    assert tampilan.status("KODE_BARU") == ("", "Kode baru")
    assert "<svg" in tampilan.ikon("home")
    assert 1 <= tampilan.lajur("EMP-0042") <= 6


def test_outbox_tidak_menganggap_terkirim_kalau_webhook_belum_diatur():
    from modules.integrasi.outbox import kirim_satu
    cfg = {"WEBHOOK_URL": {"CRM": "http://127.0.0.1:9/api/v1/events"}, "WEBHOOK_SECRET": {}}
    galat = kirim_satu({"payload": {"event_id": "evt_x"}, "modul_mitra": "SEMUA", "correlation_id": None,
                        "event_id": "evt_x"}, cfg)
    assert galat == ["CRM: webhook belum diatur", "SCM: webhook belum diatur", "FINANCE: webhook belum diatur"]


def test_kirim_batch_diam_kalau_tidak_ada_webhook_siap():
    from modules.integrasi.outbox import kirim_batch
    # Tidak menyentuh database sama sekali kalau belum ada satu pun webhook yang diatur.
    assert kirim_batch({"WEBHOOK_URL": {}, "WEBHOOK_SECRET": {}}) == 0


def test_usulan_kpi_teknisi():
    from modules.kinerja.aktivitas import usulan_kpi
    assert usulan_kpi(0, 0, None, 0) is None
    assert usulan_kpi(2, 0, None, 0) is None                     # semua tiket masih dikerjakan
    assert usulan_kpi(4, 3, None, 0) == 75.0                     # hanya penyelesaian
    assert usulan_kpi(0, 0, 4.5, 2) == 90.0                      # hanya rating
    assert usulan_kpi(4, 3, 4.5, 2) == round(0.7 * 90 + 0.3 * 75, 2)
    assert usulan_kpi(0, 2, None, 0) == 100.0                    # ditugaskan bulan lalu, selesai bulan ini
    assert usulan_kpi(1, 3, None, 0) == 100.0                    # penyelesaian tidak lebih dari 100%


def test_periode_kpi_sama_dengan_periode_gaji():
    from datetime import date
    from modules.kinerja.aktivitas import geser, periode, periode_untuk
    assert periode_untuk(date(2026, 11, 24))["kode"] == "2026-12"     # lewat tanggal 20 masuk periode berikutnya
    assert periode_untuk(date(2026, 11, 20))["kode"] == "2026-11"
    jan = periode(2027, 1)
    assert (jan["mulai"], jan["akhir"], jan["kode_payroll"]) == (date(2026, 12, 21), date(2027, 1, 20), "PAY-2027-01")
    assert geser(jan, -1)["kode"] == "2026-12" and geser(periode(2026, 12), 1)["kode"] == "2027-01"
    assert periode_untuk(date(2026, 11, 24), "2026-13")["kode"] == "2026-12"   # bulan tidak valid diabaikan


def test_lama_pengerjaan_dalam_menit_kalau_kurang_dari_sejam():
    from modules.kinerja.aktivitas import lama_teks
    assert lama_teks(None) == "–"
    assert lama_teks(0.004) == "< 1 menit"
    assert lama_teks(0.0193) == "1 menit"
    assert lama_teks(0.5) == "30 menit"
    assert lama_teks(4.5) == "4,5 jam"


def test_insentif_tiket_masuk_slip():
    from modules.payroll.hitung import hitung_karyawan
    k = {"gaji_pokok": 5_000_000, "tunjangan_jabatan": 0}
    baris = {b[0]: b for b in hitung_karyawan(k, 20, 0, 0, [], bonus_referral=2, tiket_selesai=3)}
    assert baris["INSENTIF_TIKET"][1] == 75_000 and baris["INSENTIF_TIKET"][2] == 3
    assert baris["BONUS_REFERRAL"][1] == 20_000
    assert "INSENTIF_TIKET" not in {b[0] for b in hitung_karyawan(k, 20, 0, 0, [])}


def test_gaji_prorata_karyawan_baru():
    from modules.payroll.hitung import hitung_karyawan
    k = {"gaji_pokok": 10_000_000, "tunjangan_jabatan": 1_000_000}
    baris = {b[0]: b for b in hitung_karyawan(k, 22, 0, 0, [], prorata=(11, 22))}
    assert baris["GAJI_POKOK"][1] == 5_000_000 and baris["GAJI_POKOK"][5] == "prorata 11/22 hari kerja"
    assert baris["TUNJ_JABATAN"][1] == 500_000
    assert baris["JHT_KRY"][4] == 5_500_000          # BPJS dari upah yang dibayar
    penuh = {b[0]: b for b in hitung_karyawan(k, 22, 0, 0, [], prorata=(22, 22))}
    assert penuh["GAJI_POKOK"][1] == 10_000_000 and penuh["GAJI_POKOK"][5] is None
