"""Persetujuan tahap 1 (atasan) dan keputusan tahap HR (Manajer HR)."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request

from core.errors import GagalPutus
from modules.karyawan import services as karyawan_services
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import services
from .schemas import SARINGAN

router = APIRouter(include_in_schema=False)


@router.get("/persetujuan")
def daftar(request: Request, f: str = "semua", p=Depends(butuh_menu("persetujuan"))):
    f = f if f in SARINGAN else "semua"
    semua = services.antrean_persetujuan(p.karyawan_id)
    antrean = [a for a in semua if f == "semua" or a["jenis"] == f]
    hari = hari_ini(request)
    return render(request, "persetujuan.html", aktif="persetujuan", hari=hari, saring=f, saringan=SARINGAN,
                  antrean=services.konteks_antrean(antrean), jumlah={
                      "semua": len(semua), "cuti": sum(1 for a in semua if a["jenis"] == "cuti"),
                      "lembur": sum(1 for a in semua if a["jenis"] == "lembur")},
                  riwayat=services.riwayat_keputusan(p.karyawan_id),
                  ringkas=services.ringkasan_keputusan(p.karyawan_id, hari))


@router.post("/persetujuan/{jenis}/{nomor}")
def putuskan(request: Request, jenis: str, nomor: int, keputusan: str = Form(""), catatan: str = Form(""),
             kembali: str = Form("/persetujuan"), csrf: str = Form(""), p=Depends(butuh_menu("persetujuan"))):
    cek_csrf(request, csrf)
    if jenis not in ("cuti", "lembur") or keputusan not in ("setuju", "tolak"):
        raise HTTPException(404)
    kembali = kembali if kembali in ("/", "/persetujuan") else "/persetujuan"
    fungsi = services.putuskan_cuti if jenis == "cuti" else services.putuskan_lembur
    try:
        pesan = fungsi(p.karyawan_id, nomor, keputusan == "setuju", catatan[:500])
    except GagalPutus as e:
        return alihkan(kembali, str(e))
    return alihkan(kembali, pesan)


@router.get("/keputusan")
def keputusan(request: Request, p=Depends(butuh_menu("keputusan"))):
    hari = hari_ini(request)
    return render(request, "keputusan.html", aktif="keputusan", hari=hari,
                  payroll=services.payroll_menunggu(),
                  cuti=services.konteks_antrean(services.antrean_tahap2(p.karyawan_id)),
                  kontrak=karyawan_services.kontrak_berakhir(hari), riwayat=services.riwayat_manajer(p.karyawan_id))


@router.post("/keputusan/{jenis}/{nomor}")
def putuskan_tahap2(request: Request, jenis: str, nomor: int, keputusan: str = Form(""), catatan: str = Form(""),
             csrf: str = Form(""), p=Depends(butuh_menu("keputusan"))):
    cek_csrf(request, csrf)
    if jenis not in ("cuti", "payroll") or keputusan not in ("setuju", "tolak"):
        raise HTTPException(404)
    fungsi = services.putuskan_cuti_tahap2 if jenis == "cuti" else services.putuskan_payroll
    try:
        pesan = fungsi(p.karyawan_id, nomor, keputusan == "setuju", catatan[:500])
    except GagalPutus as e:
        return alihkan("/keputusan", str(e))
    return alihkan("/keputusan", pesan)
