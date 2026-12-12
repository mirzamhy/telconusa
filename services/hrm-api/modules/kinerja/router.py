"""KPI karyawan (Staf/Manajer HR) dan Kinerja saya (karyawan)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from modules.payroll.hitung import BONUS_REFERRAL_PER_USE, INSENTIF_PER_TIKET
from web.akses import butuh_menu
from web.tampilan import hari_ini, render

from . import aktivitas

router = APIRouter(include_in_schema=False)
TARIF = {"tiket": INSENTIF_PER_TIKET, "referral": BONUS_REFERRAL_PER_USE}


def periode_halaman(request, bulan):
    """(hari, periode yang dilihat, navigasi bulan sebelum/sesudah). Periode setelah bulan berjalan tidak dibuka."""
    hari = hari_ini(request)
    p = aktivitas.periode_untuk(hari, bulan)
    berjalan = aktivitas.periode_untuk(hari)
    if p["akhir"] > berjalan["akhir"]:
        p = berjalan
    return hari, p, {"lalu": aktivitas.geser(p, -1),
                     "depan": aktivitas.geser(p, 1) if p["kode"] != berjalan["kode"] else None,
                     "berjalan": p["kode"] == berjalan["kode"]}


# KPI karyawan (HR)

@router.get("/kpi")
def kpi(request: Request, bulan: str = "", u=Depends(butuh_menu("kpi"))):
    hari, p, nav = periode_halaman(request, bulan)
    return render(request, "hr/kpi.html", aktif="kpi", hari=hari, p=p, navp=nav, tarif=TARIF,
                  baris=aktivitas.ringkasan(p, hari))


# Kinerja saya (karyawan)

@router.get("/kinerja-saya")
def kinerja_saya(request: Request, bulan: str = "", u=Depends(butuh_menu("kinerja_saya"))):
    hari, p, nav = periode_halaman(request, bulan)
    return render(request, "saya/kinerja.html", aktif="kinerja_saya", hari=hari, p=p, navp=nav, tarif=TARIF,
                  r=aktivitas.satu(p, hari, u.karyawan_id), lini=aktivitas.linimasa(p, u.karyawan_id),
                  dasar_url="/kinerja-saya?")


@router.get("/kinerja")
def kinerja_lama():
    """Alamat lama halaman kinerja, sekarang ada di /kpi."""
    return RedirectResponse("/kpi", 303)
