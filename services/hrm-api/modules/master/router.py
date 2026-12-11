"""Halaman Data master: departemen, jabatan, dan area kerja (Staf HR, Manajer HR)."""
from fastapi import APIRouter, Depends, Form, Request

from core.errors import GagalPutus
from web.akses import butuh_menu, cek_csrf
from web.tampilan import alihkan, render

from . import services
from .schemas import BAGIAN, JENIS_LOKASI, KELOMPOK_KERJA

router = APIRouter(include_in_schema=False)


def _jalankan(bagian, fungsi, *args):
    try:
        return alihkan(f"/data-master?tab={bagian}", fungsi(*args))
    except GagalPutus as e:
        return alihkan(f"/data-master?tab={bagian}", str(e))


@router.get("/data-master")
def halaman(request: Request, tab: str = "departemen", p=Depends(butuh_menu("master"))):
    bagian = tab if tab in dict(BAGIAN) else "departemen"
    return render(request, "data_master.html", aktif="master", bagian=bagian, daftar_bagian=BAGIAN,
                  departemen=services.daftar_departemen(),
                  jabatan=services.daftar_jabatan() if bagian == "jabatan" else [],
                  area=services.daftar_area() if bagian == "area" else [],
                  kelompok_kerja=KELOMPOK_KERJA, jenis_lokasi=JENIS_LOKASI)


@router.post("/data-master/departemen")
def tambah_departemen(request: Request, nama: str = Form(""), pusat_biaya: str = Form(""), csrf: str = Form(""),
                      p=Depends(butuh_menu("master"))):
    cek_csrf(request, csrf)
    return _jalankan("departemen", services.tambah_departemen, nama, pusat_biaya)


@router.post("/data-master/jabatan")
def tambah_jabatan(request: Request, departemen_id: int = Form(...), nama: str = Form(""), kelompok: str = Form(""),
                   tunjangan: int = Form(0), csrf: str = Form(""), p=Depends(butuh_menu("master"))):
    cek_csrf(request, csrf)
    return _jalankan("jabatan", services.tambah_jabatan, departemen_id, nama, kelompok, tunjangan)


@router.post("/data-master/jabatan/{jabatan_id}/tunjangan")
def ubah_tunjangan(request: Request, jabatan_id: int, tunjangan: int = Form(...), csrf: str = Form(""),
                   p=Depends(butuh_menu("master"))):
    cek_csrf(request, csrf)
    return _jalankan("jabatan", services.ubah_tunjangan, jabatan_id, tunjangan)


@router.post("/data-master/area")
def tambah_area(request: Request, kode: str = Form(""), nama: str = Form(""), kota: str = Form(""), jenis: str = Form(""),
                latitude: float = Form(...), longitude: float = Form(...), radius: int = Form(200), csrf: str = Form(""),
                p=Depends(butuh_menu("master"))):
    cek_csrf(request, csrf)
    return _jalankan("area", services.tambah_area, kode, nama, kota, jenis, latitude, longitude, radius)
