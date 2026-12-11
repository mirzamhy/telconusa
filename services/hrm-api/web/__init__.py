"""Dashboard web HRMS. Dipasang ke aplikasi FastAPI yang sama dengan API integrasi."""
from urllib.parse import quote

from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from core.sesi import PembatasLogin

from .tampilan import AKAR, render

JUDUL_GALAT = {
    400: ("Formulir tidak bisa diproses", "Muat ulang halaman lalu coba lagi."),
    403: ("Halaman ini bukan untuk peran Anda", "Menu yang Anda buka tidak termasuk hak akses akun ini."),
    404: ("Halaman tidak ditemukan", "Alamatnya mungkin salah ketik atau halamannya sudah dipindah."),
    500: ("Server sedang bermasalah", "Coba lagi sebentar lagi. Kalau masih gagal, kabari Staf HR."),
}


def halaman_galat(request, kode, pesan=None):
    judul, teks = JUDUL_GALAT.get(kode, JUDUL_GALAT[500])
    if kode == 500:
        # Jangan memuat menu (butuh database) di halaman galat server.
        request.state.pengguna = None
    return render(request, "galat.html", status=kode, judul=judul, teks=pesan or teks, kode=kode)


def pasang_web(app):
    from modules.absensi import router as absensi
    from modules.akun import router as akun
    from modules.auth import router as auth
    from modules.beranda import router as beranda
    from modules.cuti import router as cuti
    from modules.integrasi import router as integrasi
    from modules.karyawan import router as karyawan
    from modules.koneksi import router as koneksi
    from modules.kinerja import router as kinerja
    from modules.master import router as master
    from modules.payroll import router as payroll
    from modules.referral import router as referral
    from modules.persetujuan import router as persetujuan
    from modules.rekrutmen import router as rekrutmen

    from . import placeholder
    from .akses import PerluMasuk

    app.state.pembatas_login = PembatasLogin()
    app.state.halaman_galat = halaman_galat
    app.mount("/static", StaticFiles(directory=str(AKAR / "static")), name="static")
    for modul in (auth, beranda, akun, integrasi, koneksi, karyawan, persetujuan, absensi, cuti, kinerja, rekrutmen, master, payroll,
                  referral, placeholder):
        app.include_router(modul.router)

    # Tautan lama aplikasi divisi menunjuk :3002/login (dulu apps/hrm-web); arahkan ke dashboard HRM.
    @app.get("/login", include_in_schema=False)
    def login_lama(lanjut: str | None = None):
        target = f"/masuk?lanjut={quote(lanjut)}" if lanjut else "/masuk"
        return RedirectResponse(target, status_code=307)

    @app.exception_handler(PerluMasuk)
    async def perlu_masuk(request, e: PerluMasuk):
        return RedirectResponse(f"/masuk?lanjut={quote(e.lanjut)}", status_code=303)
