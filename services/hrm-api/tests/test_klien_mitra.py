"""Klien HRM ke API kelompok lain: jawaban tunnel ngrok yang mati, jawaban bukan JSON, dan bentuk cek anggaran.

Tidak butuh database; requests.request diganti respons palsu.
"""
import pytest
import requests

from core.errors import ApiError
from modules.integrasi import klien as modul_klien
from modules.integrasi.klien import KlienModul


def respons(status, body=b"", headers=None, url="https://finance.test/api/v1/commissions?period=PAY-2026-12"):
    r = requests.Response()
    r.status_code = status
    r._content = body
    r.headers.update(headers or {})
    r.request = requests.Request("GET", url).prepare()
    return r


@pytest.fixture
def klien(monkeypatch):
    monkeypatch.setattr(modul_klien.time, "sleep", lambda s: None)
    return KlienModul("FINANCE", "https://finance.test", None, token_sendiri=lambda: "t")


def test_tunnel_ngrok_mati_jadi_partner_unavailable(klien, monkeypatch):
    html = b"<html>ERR_NGROK_3200 endpoint offline</html>"
    monkeypatch.setattr(modul_klien.requests, "request",
                        lambda *a, **k: respons(404, html, {"ngrok-error-code": "ERR_NGROK_3200"}))
    with pytest.raises(ApiError) as e:
        klien.panggil("GET", "/commissions")
    assert e.value.code == "PARTNER_UNAVAILABLE" and "ERR_NGROK_3200" in e.value.message


def test_endpoint_belum_ada_pesannya_jelas(klien, monkeypatch):
    monkeypatch.setattr(modul_klien.requests, "request", lambda *a, **k: respons(404, b'{"detail":"Not Found"}'))
    with pytest.raises(ApiError) as e:
        klien.panggil("GET", "/commissions")
    assert e.value.details["partner_status"] == 404
    assert "/api/v1/commissions belum disediakan" in e.value.message


def test_jawaban_bukan_json_tidak_membuat_500(klien, monkeypatch):
    monkeypatch.setattr(modul_klien.requests, "request", lambda *a, **k: respons(200, b"<html>halaman</html>"))
    with pytest.raises(ApiError) as e:
        klien.panggil("GET", "/commissions")
    assert e.value.code == "PARTNER_ERROR"


def test_galat_validasi_fastapi_diteruskan(klien, monkeypatch):
    body = b'{"detail":[{"loc":["body","cost_center_code"],"msg":"Field required"}]}'
    monkeypatch.setattr(modul_klien.requests, "request", lambda *a, **k: respons(422, body))
    with pytest.raises(ApiError) as e:
        klien.panggil("POST", "/budgets/check", json={})
    assert "cost_center_code" in e.value.message


def test_cek_anggaran_memakai_nama_field_kontrak(monkeypatch):
    dikirim = {}

    class Palsu:
        def panggil(self, method, path, **kwargs):
            dikirim.update(method=method, path=path, **kwargs)
            return {"approved": True}

    monkeypatch.setattr(modul_klien, "klien", lambda cfg, modul: Palsu())
    assert modul_klien.cek_anggaran({}, "CC-OPS", 60000000, 2026, "Rekrutmen Teknisi Lapangan") == {"approved": True}
    assert dikirim["path"] == "/budgets/check"
    assert dikirim["json"]["cost_center_code"] == "CC-OPS"
    assert dikirim["json"]["amount"] == 60000000 and dikirim["json"]["fiscal_year"] == 2026
