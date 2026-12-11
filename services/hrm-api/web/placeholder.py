"""Halaman menu yang modulnya belum dibangun. Route dibuat otomatis dari menu.MENU."""
from fastapi import APIRouter, Depends, Request

from . import menu
from .akses import butuh_menu
from .tampilan import render

router = APIRouter(include_in_schema=False)


def _halaman(m):
    def halaman(request: Request, p=Depends(butuh_menu(m.kunci))):
        return render(request, "placeholder.html", aktif=m.kunci, rencana=m.rencana)
    return halaman


for _m in menu.MENU:
    if _m.placeholder:
        router.add_api_route(_m.url, _halaman(_m), methods=["GET"], name=f"menu_{_m.kunci}")
