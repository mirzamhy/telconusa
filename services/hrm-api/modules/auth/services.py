"""Kueri akun untuk proses masuk dan sesi."""
from core import db

from .models import Pengguna

_SQL_PENGGUNA = """
select p.pengguna_id, p.karyawan_id, p.username, p.password_hash, p.is_aktif,
       k.nama_lengkap as nama, j.nama_jabatan as jabatan,
       coalesce(array_agg(r.nama_peran) filter (where r.nama_peran is not null), '{{}}') as peran
  from hrm.pengguna p
  join hrm.karyawan k using (karyawan_id)
  join hrm.jabatan j using (jabatan_id)
  left join hrm.pengguna_peran pp using (pengguna_id)
  left join hrm.peran r using (peran_id)
 where {kondisi}
 group by p.pengguna_id, k.nama_lengkap, j.nama_jabatan"""


def _jadi(row):
    return Pengguna(row["pengguna_id"], row["karyawan_id"], row["username"], row["nama"],
                    row["jabatan"], frozenset(row["peran"]))


def pengguna_login(username):
    """Baris lengkap termasuk password_hash dan is_aktif, untuk proses masuk.
    Dashboard menerima username atau email kantor (sama seperti POST /api/v1/auth/login)."""
    return db.satu(
        _SQL_PENGGUNA.format(kondisi="(p.username = lower(%s) or lower(k.email_kantor) = lower(%s))"),
        (username, username),
    )


def pengguna_by_id(pengguna_id):
    row = db.satu(_SQL_PENGGUNA.format(kondisi="p.pengguna_id = %s and p.is_aktif"), (pengguna_id,))
    return _jadi(row) if row else None


def pengguna_demo(usernames):
    rows = db.semua(_SQL_PENGGUNA.format(kondisi="p.username = any(%s) and p.is_aktif"), (list(usernames),))
    urut = {u: i for i, u in enumerate(usernames)}
    return sorted((_jadi(r) for r in rows), key=lambda p: urut[p.username])


def catat_login(pengguna_id):
    db.satu("update hrm.pengguna set login_terakhir = now() where pengguna_id = %s returning 1", (pengguna_id,))
