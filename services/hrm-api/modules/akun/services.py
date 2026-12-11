"""Kelola akun pengguna dan perannya."""
from core import db
from core.sesi import hash_password


def _isi_peran(conn, pengguna_id, peran):
    conn.execute("delete from hrm.pengguna_peran where pengguna_id = %s", (pengguna_id,))
    conn.execute("""insert into hrm.pengguna_peran (pengguna_id, peran_id)
                    select %s, peran_id from hrm.peran where nama_peran = any(%s)""",
                 (pengguna_id, list(peran)))


def buat_akun(karyawan_id, username, password, peran):
    with db.transaksi() as conn:
        pid = conn.execute("""insert into hrm.pengguna (karyawan_id, username, password_hash)
                              values (%s, %s, %s) returning pengguna_id""",
                           (karyawan_id, username.lower(), hash_password(password))).fetchone()["pengguna_id"]
        _isi_peran(conn, pid, peran)
    return pid


def ubah_peran(pengguna_id, peran):
    with db.transaksi() as conn:
        _isi_peran(conn, pengguna_id, peran)


def ubah_status(pengguna_id, aktif):
    db.satu("update hrm.pengguna set is_aktif = %s where pengguna_id = %s returning 1", (aktif, pengguna_id))


def atur_password(pengguna_id, password):
    db.satu("update hrm.pengguna set password_hash = %s where pengguna_id = %s returning 1",
            (hash_password(password), pengguna_id))


def username_dipakai(username):
    return db.satu("select 1 from hrm.pengguna where username = lower(%s)", (username,)) is not None


def karyawan_punya_akun(karyawan_id):
    return db.satu("select 1 from hrm.pengguna where karyawan_id = %s", (karyawan_id,)) is not None


AKUN_DEMO = [
    ("EMP-0042", "rina", ["KARYAWAN"]),
    ("EMP-0007", "teguh", ["KARYAWAN", "ATASAN"]),
    ("EMP-0010", "lina", ["KARYAWAN", "STAF_HR"]),
    ("EMP-0003", "dimas", ["KARYAWAN", "STAF_PAYROLL"]),
    ("EMP-0002", "sari", ["KARYAWAN", "MANAJER_HR", "ADMIN_SISTEM"]),
]


# Akun untuk login aplikasi kelompok lain di monorepo TelcoNusa (POST /api/v1/auth/login, kolom email
# diisi email kantor). Di dashboard HRM mereka hanya Karyawan. Dibuat dengan: py cli.py akun-mitra
AKUN_MITRA = [
    ("EMP-0001", "hendra", ["KARYAWAN"]),   # DIRECTOR
    ("EMP-0004", "maya", ["KARYAWAN"]),     # FINANCE_MANAGER
    ("EMP-0005", "fajar", ["KARYAWAN"]),    # AP_STAFF
    ("EMP-0006", "agus", ["KARYAWAN"]),     # SCM_MANAGER
    ("EMP-0008", "dewi", ["KARYAWAN"]),     # PROCUREMENT_STAFF
    ("EMP-0048", "wulan", ["KARYAWAN"]),    # WAREHOUSE_STAFF
    ("EMP-0046", "nadia", ["KARYAWAN"]),    # CS_AGENT
]


def buat_akun_mitra(password):
    """Sama seperti buat_akun_demo, untuk AKUN_MITRA."""
    dibuat = []
    for kid, username, peran in AKUN_MITRA:
        if karyawan_punya_akun(kid) or username_dipakai(username):
            continue
        if not db.satu("select 1 from hrm.karyawan where karyawan_id = %s", (kid,)):
            continue
        buat_akun(kid, username, password, peran)
        dibuat.append(username)
    return dibuat


def buat_akun_demo(password):
    """Buat akun demo yang belum ada. Kembalikan daftar username yang baru dibuat."""
    dibuat = []
    for kid, username, peran in AKUN_DEMO:
        if karyawan_punya_akun(kid) or username_dipakai(username):
            continue
        if not db.satu("select 1 from hrm.karyawan where karyawan_id = %s", (kid,)):
            continue
        buat_akun(kid, username, password, peran)
        dibuat.append(username)
    return dibuat


def daftar_akun():
    return db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan,
               p.pengguna_id, p.username, p.is_aktif, p.login_terakhir,
               coalesce(array_agg(r.nama_peran order by r.peran_id)
                        filter (where r.nama_peran is not null), '{}') as peran
          from hrm.karyawan k
          join hrm.jabatan j using (jabatan_id)
          left join hrm.pengguna p using (karyawan_id)
          left join hrm.pengguna_peran pp using (pengguna_id)
          left join hrm.peran r using (peran_id)
         where k.status_kerja in ('ONBOARDING', 'PROBATION', 'AKTIF')
         group by k.karyawan_id, j.nama_jabatan, p.pengguna_id
         order by p.pengguna_id is null, k.nama_lengkap""")
