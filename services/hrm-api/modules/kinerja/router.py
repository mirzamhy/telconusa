"""KPI karyawan (Staf/Manajer HR), Kinerja saya (karyawan), Sertifikat & disiplin (HR)."""
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from core.errors import GagalPutus
from modules.absensi import services as absensi_services
from modules.payroll.hitung import BONUS_REFERRAL_PER_USE, INSENTIF_PER_TIKET
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import aktivitas, services

router = APIRouter(include_in_schema=False)
TARIF = {"tiket": INSENTIF_PER_TIKET, "referral": BONUS_REFERRAL_PER_USE}


def _jalankan(tujuan, fungsi, *args):
    try:
        return alihkan(tujuan, fungsi(*args))
    except GagalPutus as e:
        return alihkan(tujuan, str(e))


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


# ---------- KPI karyawan (HR) ----------

@router.get("/kpi")
def kpi(request: Request, bulan: str = "", u=Depends(butuh_menu("kpi"))):
    hari, p, nav = periode_halaman(request, bulan)
    return render(request, "hr/kpi.html", aktif="kpi", hari=hari, p=p, navp=nav, tarif=TARIF,
                  baris=aktivitas.ringkasan(p, hari))


# ---------- Kinerja saya (karyawan) ----------

@router.get("/kinerja-saya")
def kinerja_saya(request: Request, bulan: str = "", u=Depends(butuh_menu("kinerja_saya"))):
    hari, p, nav = periode_halaman(request, bulan)
    return render(request, "saya/kinerja.html", aktif="kinerja_saya", hari=hari, p=p, navp=nav, tarif=TARIF,
                  r=aktivitas.satu(p, hari, u.karyawan_id), lini=aktivitas.linimasa(p, u.karyawan_id),
                  dasar_url="/kinerja-saya?")


# ---------- Sertifikat & disiplin (HR) ----------

@router.get("/kinerja")
def kinerja_lama(tab: str = ""):
    """Alamat lama: penilaian dan aktivitas pindah ke /kpi, sertifikat dan disiplin ke /sertifikat."""
    return RedirectResponse(f"/sertifikat?tab={tab}" if tab in ("sertifikat", "disiplin") else "/kpi", 303)


@router.get("/sertifikat")
def sertifikat_halaman(request: Request, tab: str = "sertifikat", u=Depends(butuh_menu("sertifikat"))):
    hari = hari_ini(request)
    bagian = tab if tab in ("sertifikat", "disiplin") else "sertifikat"
    sertifikat, semua = services.sertifikat_semua(hari), absensi_services.karyawan_aktif()
    punya_k3 = {s["karyawan_id"] for s in sertifikat if s["status_sertifikat"] == "AKTIF"
                and s["jenis_sertifikat"] == "K3_KETINGGIAN" and (s["sisa_hari"] is None or s["sisa_hari"] >= 0)}
    tanpa_k3 = [o for o in semua if o["kelompok_kerja"] == "TEKNISI" and o["karyawan_id"] not in punya_k3]
    return render(request, "hr/sertifikat.html", aktif="sertifikat", hari=hari, bagian=bagian, sertifikat=sertifikat,
                  disiplin=services.disiplin_semua(), semua=semua, tanpa_k3=tanpa_k3)


@router.post("/sertifikat")
def sertifikat(request: Request, karyawan_id: str = Form(""), jenis: str = Form(""), nama: str = Form(""),
               nomor: str = Form(""), terbit: date = Form(...), kedaluwarsa: str = Form(""), csrf: str = Form(""),
               u=Depends(butuh_menu("sertifikat"))):
    cek_csrf(request, csrf)
    return _jalankan("/sertifikat", services.simpan_sertifikat, karyawan_id, jenis, nama, nomor, terbit,
                     date.fromisoformat(kedaluwarsa) if kedaluwarsa else None)


@router.post("/sertifikat/{sid}/cabut")
def cabut(request: Request, sid: int, csrf: str = Form(""), u=Depends(butuh_menu("sertifikat"))):
    cek_csrf(request, csrf)
    return _jalankan("/sertifikat", services.cabut_sertifikat, sid)


@router.post("/disiplin")
def disiplin(request: Request, karyawan_id: str = Form(""), jenis: str = Form(""), alasan: str = Form(""),
             mulai: date = Form(...), akhir: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("sertifikat"))):
    cek_csrf(request, csrf)
    return _jalankan("/sertifikat?tab=disiplin", services.simpan_disiplin, u.karyawan_id, karyawan_id, jenis, alasan,
                     mulai, date.fromisoformat(akhir) if akhir else None)


@router.post("/disiplin/{did}/{status}")
def disiplin_status(request: Request, did: int, status: str, csrf: str = Form(""),
                    u=Depends(butuh_menu("sertifikat"))):
    cek_csrf(request, csrf)
    return _jalankan("/sertifikat?tab=disiplin", services.ubah_disiplin, did, status.upper())
