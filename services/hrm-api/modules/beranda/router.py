"""Beranda, sesuai peran utama pengguna."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from web import menu
from web.akses import pengguna_aktif
from web.tampilan import hari_ini, render

from . import services

router = APIRouter(include_in_schema=False)


@router.get("/")
def beranda(request: Request, p=Depends(pengguna_aktif)):
    jenis = menu.beranda_untuk(p.peran)
    if jenis is None:
        raise HTTPException(403)
    if jenis == "koneksi":
        return RedirectResponse("/koneksi", status_code=303)
    hari = hari_ini(request)
    data = getattr(services, f"beranda_{jenis}")(p, hari)
    return render(request, f"beranda/{jenis}.html", aktif="beranda", hari=hari, **data)
