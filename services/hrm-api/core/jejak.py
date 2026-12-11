"""Jejak panggilan masuk dari CRM, SCM, dan Finance sejak API dinyalakan.

Dipakai halaman Koneksi modul untuk menjawab "apakah kelompok lain sedang memanggil kita".
Disimpan di memori saja: hilang saat API dimatikan, dan itu memang cukup untuk status koneksi.
Event masuk tetap tercatat permanen di hrm.catatan_event.
"""
import threading
from datetime import datetime

from core.waktu import WIB

_kunci = threading.Lock()


def catat(app, modul, jenis, keterangan, berhasil=True):
    """jenis: 'token' (minta token), 'api' (memanggil endpoint), 'event' (mengirim webhook)."""
    if not modul:
        return
    data = getattr(app.state, "jejak", None)
    if data is None:
        return
    with _kunci:
        m = data.setdefault(modul.upper(), {})
        lama = m.get(jenis, {})
        m[jenis] = {"waktu": datetime.now(WIB), "keterangan": keterangan, "berhasil": berhasil,
                    "jumlah": lama.get("jumlah", 0) + 1}


def ambil(app, modul):
    with _kunci:
        return dict(getattr(app.state, "jejak", {}).get(modul, {}))
