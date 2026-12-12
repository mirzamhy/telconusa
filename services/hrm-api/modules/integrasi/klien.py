"""Memanggil API kelompok lain (Finance, CRM, SCM) dari sisi HRM."""
import time
import uuid

import requests

from core.errors import ApiError

COBA_ULANG = [1, 3, 9]   # detik, untuk 429 dan 5xx

# ngrok versi gratis menampilkan halaman peringatan untuk browser. Header ini memastikan
# panggilan dari server selalu langsung sampai ke API kelompok lain.
HEADER_NGROK = {"ngrok-skip-browser-warning": "1"}


def _json_atau_none(resp):
    try:
        return resp.json() if resp.content else {}
    except ValueError:
        return None


def _kode_galat(body):
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body["error"].get("code")
    return None


def _pesan_galat(resp, body):
    """Pesan galat mitra: format kontrak {error:{message}}, FastAPI {detail}, atau 404 endpoint belum ada."""
    if isinstance(body, dict):
        if isinstance(body.get("error"), dict) and body["error"].get("message"):
            return body["error"]["message"]
        if body.get("detail") == "Not Found":
            return f"endpoint {resp.request.path_url.split('?')[0]} belum disediakan"
        if body.get("detail"):
            return str(body["detail"])[:300]
    return f"HTTP {resp.status_code}"


class KlienModul:
    def __init__(self, modul, base_url, client_secret, timeout=10, token_sendiri=None):
        if not base_url:
            raise ApiError(503, "PARTNER_NOT_CONFIGURED", f"BASE_URL_{modul} belum diisi di .env")
        # Monorepo TelcoNusa: token layanan dibuat sendiri dengan JWT_SECRET bersama, tanpa POST /auth/token.
        self.token_sendiri = token_sendiri
        if not client_secret and not token_sendiri:
            raise ApiError(503, "PARTNER_NOT_CONFIGURED", f"HRM_CLIENT_SECRET_DI_{modul} belum diisi di .env")
        self.modul = modul
        self.base_url = base_url.rstrip("/")
        self.client_secret = client_secret
        self.timeout = timeout
        self._token = None
        self._token_habis = 0

    def _ambil_token(self):
        if self.token_sendiri:
            return self.token_sendiri()
        if self._token and time.time() < self._token_habis - 30:
            return self._token
        try:
            resp = requests.post(f"{self.base_url}/api/v1/auth/token", timeout=self.timeout, headers=HEADER_NGROK,
                                 json={"grant_type": "client_credentials", "client_id": "HRM",
                                       "client_secret": self.client_secret})
        except requests.RequestException:
            raise ApiError(503, "PARTNER_UNAVAILABLE", f"API {self.modul} tidak bisa dihubungi")
        if resp.status_code in (400, 401, 403):
            raise ApiError(502, "PARTNER_AUTH_FAILED", f"{self.modul} menolak client_secret HRM (HTTP {resp.status_code})")
        if resp.status_code >= 300:
            raise ApiError(503, "PARTNER_UNAVAILABLE", f"Token dari {self.modul} gagal (HTTP {resp.status_code})")
        body = resp.json()
        self._token = body["access_token"]
        self._token_habis = time.time() + body.get("expires_in", 3600)
        return self._token

    def panggil(self, method, path, correlation_id=None, idempotency_key=None, **kwargs):
        headers = {**HEADER_NGROK, "Authorization": f"Bearer {self._ambil_token()}",
                   "X-Correlation-Id": correlation_id or "HRM-" + uuid.uuid4().hex[:12]}
        if method == "POST":
            headers["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())

        for i, jeda in enumerate([0] + COBA_ULANG):
            time.sleep(jeda)
            try:
                resp = requests.request(method, f"{self.base_url}/api/v1{path}", headers=headers,
                                        timeout=self.timeout, **kwargs)
            except requests.RequestException:
                if i == len(COBA_ULANG):
                    raise ApiError(503, "PARTNER_UNAVAILABLE", f"API {self.modul} tidak bisa dihubungi")
                continue
            if resp.status_code == 401 and i == 0:
                self._token = None
                headers["Authorization"] = f"Bearer {self._ambil_token()}"
                continue
            # Tunnel mitra yang mati dijawab oleh ngrok/Cloudflare sendiri (halaman HTML), bukan oleh API mereka.
            if resp.headers.get("ngrok-error-code") or resp.status_code == 530:
                raise ApiError(503, "PARTNER_UNAVAILABLE",
                               f"Tunnel {self.modul} sedang mati ({resp.headers.get('ngrok-error-code') or 'HTTP 530'})")
            if resp.status_code == 429 or resp.status_code >= 500:
                continue
            body = _json_atau_none(resp)
            if resp.status_code >= 400:
                raise ApiError(502, "PARTNER_ERROR", f"{self.modul} menolak: {_pesan_galat(resp, body)}",
                               {"partner_status": resp.status_code, "partner_code": _kode_galat(body)})
            if body is None:
                raise ApiError(502, "PARTNER_ERROR", f"{self.modul} membalas bukan JSON (HTTP {resp.status_code})")
            return body
        raise ApiError(503, "PARTNER_UNAVAILABLE", f"API {self.modul} terus gagal setelah dicoba ulang")

    def semua_halaman(self, path, params):
        """Ambil semua halaman dari endpoint yang memakai ?page=&limit=."""
        hasil, page = [], 1
        while True:
            body = self.panggil("GET", path, params=dict(params, page=page, limit=100))
            hasil.extend(body["data"])
            if len(hasil) >= body.get("total", len(hasil)) or not body["data"]:
                return hasil
            page += 1


SCOPE_HRM = ["commissions:read", "employee-loans:read", "budgets:check", "kpi:read"]


def klien(cfg, modul):
    from modules.integrasi.outbox import kontrak
    token_sendiri = None
    if kontrak(cfg, modul) == "telconusa":
        if not cfg.get("TELCONUSA_JWT_SECRET"):
            raise ApiError(503, "PARTNER_NOT_CONFIGURED", "TELCONUSA_JWT_SECRET belum diisi di .env")
        from integrasi_api.telconusa import token_layanan_hrm
        token_sendiri = lambda: token_layanan_hrm(cfg, SCOPE_HRM)  # noqa: E731
    return KlienModul(modul, cfg["BASE_URL"].get(modul), cfg["SECRET_HRM_DI"].get(modul), token_sendiri=token_sendiri)


# Fungsi yang dipakai HRM. Bentuk respons mitra masih usulan dan perlu
# disamakan dengan OpenAPI bersama.

def ambil_komisi(cfg, kode_periode):
    # GET /commissions?period= milik Finance -> [{employee_id, commission_id, amount}]
    return klien(cfg, "FINANCE").semua_halaman("/commissions", {"period": kode_periode})


def ambil_pinjaman(cfg, kode_periode):
    # GET /employee-loans?period= milik Finance -> [{employee_id, loan_id, installment}]
    return klien(cfg, "FINANCE").semua_halaman("/employee-loans", {"period": kode_periode})


def cek_anggaran(cfg, pusat_biaya, nominal, tahun, keperluan):
    # POST /budgets/check milik Finance, dipakai saat rekrutmen.
    # Nama field mengikuti contracts/openapi/finance.yaml; pusat_biaya memakai kode monorepo (CC-OPS, dst.).
    return klien(cfg, "FINANCE").panggil("POST", "/budgets/check",
                                         json={"cost_center_code": pusat_biaya, "amount": nominal,
                                               "fiscal_year": tahun, "purpose": keperluan})


def ambil_kpi(cfg, karyawan_id, periode):
    # GET /kpi?employee_id=&period= milik CRM, untuk PENILAIAN_KINERJA
    return klien(cfg, "CRM").panggil("GET", "/kpi", params={"employee_id": karyawan_id, "period": periode})
