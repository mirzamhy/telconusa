"""Struktur data akun yang sedang masuk."""
from dataclasses import dataclass

# ---------- Pengguna dan akun ----------

@dataclass(frozen=True)
class Pengguna:
    pengguna_id: int
    karyawan_id: str
    username: str
    nama: str
    jabatan: str
    peran: frozenset
