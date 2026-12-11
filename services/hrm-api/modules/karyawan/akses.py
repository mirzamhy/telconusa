"""Akses karyawan baru: akun login (HRM dan modul lain lewat POST /api/v1/auth/login) dan kode referral.

Dipanggil di transaksi yang sama dengan pembuatan karyawan, baik dari tambah karyawan maupun rekrutmen.
"""
import re
import secrets

from core.sesi import hash_password
from integrasi_api import telconusa_peta as peta

# Peran dashboard HRM menurut jabatan. Semua karyawan juga mendapat KARYAWAN (absen, cuti, slip).
PERAN_JABATAN = {
    "Manajer HR": ["MANAJER_HR"],
    "Staf HR": ["STAF_HR"],
    "Staf Payroll": ["STAF_PAYROLL"],
    "Supervisor Operasional": ["ATASAN"],
    "Sales Manager": ["ATASAN"],
    "Manajer Keuangan": ["ATASAN"],
    "Manajer SCM": ["ATASAN"],
    "Direktur Utama": ["ATASAN"],
}


def _username(conn, email, nama):
    dasar = (email.split("@")[0] if email else nama.split()[0]).lower()
    dasar = re.sub(r"[^a-z0-9._]", "", dasar) or "karyawan"
    calon, n = dasar, 1
    while conn.execute("select 1 from hrm.pengguna where username = %s", (calon,)).fetchone():
        n += 1
        calon = f"{dasar}{n}"
    return calon


def siapkan_akses(conn, karyawan_id, password=None):
    """Buat akun login dan, untuk staf sales/marketing, kode referral. Kembalikan ringkasannya.

    Tanpa `password` (DEMO_PASSWORD kosong) dibuat password sementara acak yang ditampilkan sekali ke HR.
    """
    k = conn.execute("""select k.nama_lengkap, k.email_kantor, j.nama_jabatan
                          from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
                         where k.karyawan_id = %s""", (karyawan_id,)).fetchone()
    hasil = {"username": None, "password_sementara": None, "kode_referral": None}
    if not conn.execute("select 1 from hrm.pengguna where karyawan_id = %s", (karyawan_id,)).fetchone():
        sementara = None if password else secrets.token_urlsafe(9)
        username = _username(conn, k["email_kantor"], k["nama_lengkap"])
        pid = conn.execute("""insert into hrm.pengguna (karyawan_id, username, password_hash)
                              values (%s, %s, %s) returning pengguna_id""",
                           (karyawan_id, username, hash_password(password or sementara))).fetchone()["pengguna_id"]
        peran = ["KARYAWAN"] + PERAN_JABATAN.get(k["nama_jabatan"], [])
        conn.execute("""insert into hrm.pengguna_peran (pengguna_id, peran_id)
                        select %s, peran_id from hrm.peran where nama_peran = any(%s)""", (pid, peran))
        hasil.update(username=username, password_sementara=sementara)
    if peta.role(k["nama_jabatan"]) in peta.ROLE_REFERRAL:
        kode = "REF-" + karyawan_id.replace("-", "")
        conn.execute("""insert into hrm.kode_referral (kode, karyawan_id, dibuat_oleh) values (%s, %s, 'OTOMATIS')
                        on conflict do nothing""", (kode, karyawan_id))
        hasil["kode_referral"] = conn.execute("select kode from hrm.kode_referral where karyawan_id = %s",
                                              (karyawan_id,)).fetchone()["kode"]
    return hasil


def pesan_akses(kid, akses, email):
    """Kalimat untuk HR setelah karyawan dibuat."""
    bagian = []
    if akses["username"]:
        login = f"login dengan email {email}" if email else f"login dengan username {akses['username']}"
        sandi = (f", password sementara {akses['password_sementara']}" if akses["password_sementara"]
                 else ", password demo")
        bagian.append(f"Akun dibuat: {login}{sandi}.")
    if akses["kode_referral"]:
        bagian.append(f"Kode referral {akses['kode_referral']} aktif.")
    return " ".join(bagian)
