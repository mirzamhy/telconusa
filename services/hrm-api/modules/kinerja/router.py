"""Halaman Kinerja & sertifikat (Staf HR)."""
from datetime import date

import requests
from fastapi import APIRouter, Depends, Form, Request

from core.errors import ApiError, GagalPutus
from modules.absensi import services as absensi_services
from modules.integrasi.klien import ambil_kpi
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import aktivitas, services

router = APIRouter(include_in_schema=False)


def _jalankan(tujuan, fungsi, *args):
    try:
        return alihkan(tujuan, fungsi(*args))
    except GagalPutus as e:
        return alihkan(tujuan, str(e))


# ---------- Kinerja, sertifikat, disiplin ----------

@router.get("/kinerja")
def kinerja(request: Request, tahun: int = 0, kuartal: int = 0, tab: str = "kinerja", isi: str = "",
            u=Depends(butuh_menu("kinerja"))):
    hari = hari_ini(request)
    tahun = tahun or hari.year
    kuartal = kuartal if 1 <= kuartal <= 4 else (hari.month - 1) // 3 + 1
    bagian = tab if tab in ("kinerja", "aktivitas", "sertifikat", "disiplin") else "kinerja"
    # ?isi=EMP-xxxx mengisi formulir penilaian dengan usulan KPI dari aktivitas karyawan itu.
    usulan = next(iter(aktivitas.ringkasan(tahun, kuartal, isi)), None) if isi and bagian == "kinerja" else None
    if usulan and usulan["usulan_kpi"] is not None:
        usulan["referensi"] = aktivitas.referensi_usulan(usulan)
    else:
        usulan = None
    return render(request, "hr/kinerja.html", aktif="kinerja", hari=hari, tahun=tahun, kuartal=kuartal, bagian=bagian,
                  penilaian=services.penilaian(tahun, kuartal), sertifikat=services.sertifikat_semua(hari),
                  disiplin=services.disiplin_semua(), semua=absensi_services.karyawan_aktif(),
                  aktivitas=aktivitas.ringkasan(tahun, kuartal) if bagian == "aktivitas" else [], usulan=usulan)


@router.post("/kinerja/penilaian")
def penilaian(request: Request, karyawan_id: str = Form(""), tahun: int = Form(...), kuartal: int = Form(...),
              kpi: str = Form(""), perilaku: float = Form(...), kehadiran: str = Form(""), sumber: str = Form("INTERNAL"),
              referensi: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("kinerja"))):
    cek_csrf(request, csrf)
    tujuan = f"/kinerja?tahun={tahun}&kuartal={kuartal}"
    try:
        if sumber == "CRM" and not kpi:
            r = ambil_kpi(request.app.state.cfg, karyawan_id, f"{tahun}-Q{kuartal}")
            kpi = r.get("score") if isinstance(r, dict) else None
            referensi = referensi or (r.get("kpi_id") if isinstance(r, dict) else "")
            if kpi is None:
                return alihkan(tujuan, "CRM tidak mengirim nilai KPI untuk karyawan dan kuartal ini.")
        nilai_hadir = float(kehadiran) if kehadiran else services.kehadiran_kuartal(karyawan_id, tahun, kuartal)
        if nilai_hadir is None:
            return alihkan(tujuan, "Belum ada jadwal di kuartal itu, isi nilai kehadiran secara manual.")
        return _jalankan(tujuan, services.simpan_penilaian, u.karyawan_id, karyawan_id, tahun, kuartal, float(kpi),
                         perilaku, nilai_hadir, sumber, referensi)
    except (ApiError, requests.RequestException) as e:
        return alihkan(tujuan, f"Gagal mengambil KPI dari CRM: {getattr(e, 'message', e.__class__.__name__)}")
    except ValueError:
        return alihkan(tujuan, "Nilai KPI dan kehadiran harus angka.")


@router.post("/kinerja/sertifikat")
def sertifikat(request: Request, karyawan_id: str = Form(""), jenis: str = Form(""), nama: str = Form(""),
               nomor: str = Form(""), terbit: date = Form(...), kedaluwarsa: str = Form(""), csrf: str = Form(""),
               u=Depends(butuh_menu("kinerja"))):
    cek_csrf(request, csrf)
    return _jalankan("/kinerja?tab=sertifikat", services.simpan_sertifikat, karyawan_id, jenis, nama, nomor, terbit,
                     date.fromisoformat(kedaluwarsa) if kedaluwarsa else None)


@router.post("/kinerja/sertifikat/{sid}/cabut")
def cabut(request: Request, sid: int, csrf: str = Form(""), u=Depends(butuh_menu("kinerja"))):
    cek_csrf(request, csrf)
    return _jalankan("/kinerja?tab=sertifikat", services.cabut_sertifikat, sid)


@router.post("/kinerja/disiplin")
def disiplin(request: Request, karyawan_id: str = Form(""), jenis: str = Form(""), alasan: str = Form(""),
             mulai: date = Form(...), akhir: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("kinerja"))):
    cek_csrf(request, csrf)
    return _jalankan("/kinerja?tab=disiplin", services.simpan_disiplin, u.karyawan_id, karyawan_id, jenis, alasan, mulai,
                     date.fromisoformat(akhir) if akhir else None)


@router.post("/kinerja/disiplin/{did}/{status}")
def disiplin_status(request: Request, did: int, status: str, csrf: str = Form(""), u=Depends(butuh_menu("kinerja"))):
    cek_csrf(request, csrf)
    return _jalankan("/kinerja?tab=disiplin", services.ubah_disiplin, did, status.upper())
