"""Cuti & lembur saya, dan pengajuan cuti & lembur (Staf HR)."""
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from core import db
from core.errors import GagalPutus
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, hari_ini, render

from . import services

router = APIRouter(include_in_schema=False)


def _jalankan(tujuan, fungsi, *args):
    try:
        return alihkan(tujuan, fungsi(*args))
    except GagalPutus as e:
        return alihkan(tujuan, str(e))


# ---------- Cuti & lembur ----------

@router.get("/cuti-saya")
def cuti_saya(request: Request, u=Depends(butuh_menu("cuti_saya"))):
    hari = hari_ini(request)
    return render(request, "saya/cuti.html", aktif="cuti_saya", hari=hari, jenis=services.jenis_cuti(),
                  saldo=services.saldo_saya(u.karyawan_id, hari.year), pengajuan=services.pengajuan_saya(u.karyawan_id),
                  rantai=db.semua("select * from hrm.fn_rantai_penyetuju(%s, 'CUTI', 1)", (u.karyawan_id,)))


@router.post("/cuti-saya/cuti")
def ajukan_cuti(request: Request, jenis: str = Form(""), mulai: date = Form(...), akhir: date = Form(...),
                alasan: str = Form(""), csrf: str = Form(""), u=Depends(butuh_menu("cuti_saya"))):
    cek_csrf(request, csrf)
    return _jalankan("/cuti-saya", services.ajukan_cuti, u.karyawan_id, jenis, mulai, akhir, alasan, hari_ini(request))


@router.post("/cuti-saya/lembur")
def ajukan_lembur(request: Request, tanggal: date = Form(...), jam_mulai: str = Form(...), jam_selesai: str = Form(...),
                  alasan: str = Form(""), darurat: str = Form(""), tiket: str = Form(""), csrf: str = Form(""),
                  u=Depends(butuh_menu("cuti_saya"))):
    cek_csrf(request, csrf)
    try:
        return _jalankan("/cuti-saya", services.ajukan_lembur, u.karyawan_id, tanggal, jam_mulai, jam_selesai, alasan,
                         darurat == "1", tiket, hari_ini(request))
    except ValueError:
        return alihkan("/cuti-saya", "Format jam tidak dikenali.")


@router.post("/cuti-saya/{jenis}/{nomor}/batal")
def batal(request: Request, jenis: str, nomor: int, csrf: str = Form(""), u=Depends(butuh_menu("cuti_saya"))):
    cek_csrf(request, csrf)
    if jenis not in ("cuti", "lembur"):
        raise HTTPException(404)
    return _jalankan("/cuti-saya", services.batalkan, u.karyawan_id, jenis, nomor)


# ---------- Pengajuan cuti & lembur ----------

@router.get("/cuti")
def cuti(request: Request, f: str = "menunggu", q: str = "", tahun: int = 0, u=Depends(butuh_menu("cuti"))):
    hari = hari_ini(request)
    f = f if f in ("menunggu", "disetujui", "ditolak", "semua") else "menunggu"
    tahun = tahun or hari.year
    return render(request, "hr/cuti.html", aktif="cuti", hari=hari, saring=f, cari=q, tahun=tahun,
                  pengajuan=services.semua_pengajuan(f, q), jumlah=services.jumlah_pengajuan(), saldo=services.saldo_semua(tahun))


@router.post("/cuti/saldo")
def saldo(request: Request, karyawan_id: str = Form(""), tahun: int = Form(...), hak: float = Form(...),
          csrf: str = Form(""), u=Depends(butuh_menu("cuti"))):
    cek_csrf(request, csrf)
    return _jalankan(f"/cuti?tahun={tahun}", services.atur_saldo, karyawan_id, tahun, hak)


@router.post("/cuti/saldo-awal")
def saldo_awal(request: Request, tahun: int = Form(...), csrf: str = Form(""), u=Depends(butuh_menu("cuti"))):
    cek_csrf(request, csrf)
    return _jalankan(f"/cuti?tahun={tahun}", services.isi_saldo_awal, tahun)
