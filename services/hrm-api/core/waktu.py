"""Zona waktu dan jam sekarang (WIB)."""
from datetime import datetime
from zoneinfo import ZoneInfo

WIB = ZoneInfo("Asia/Jakarta")

HARI3 = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]

BULAN3 = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def _menit(a, b):
    return int((b - a).total_seconds() // 60)


def _sekarang():
    return datetime.now(WIB)
