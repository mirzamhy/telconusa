import os

import pytest


def pytest_configure(config):
    """`REQUIRE_HRM_DB=1` dipakai CI: tes kontrak tidak boleh lolos dengan semua tes di-skip."""
    if os.environ.get("REQUIRE_HRM_DB") == "1" and not os.environ.get("TEST_DATABASE_URL"):
        raise pytest.UsageError(
            "REQUIRE_HRM_DB=1 tetapi TEST_DATABASE_URL kosong. Jalankan services/hrm-api/db/01..08 "
            "pada PostgreSQL 16 lalu isi TEST_DATABASE_URL."
        )
