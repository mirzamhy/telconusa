import os
import sys
from pathlib import Path

# Secret dan basis data uji diatur sebelum `shared.config` dan `app.database` diimpor.
os.environ["JWT_SECRET"] = "test-jwt-secret-for-finance-tests-0123456789"
os.environ["HMAC_WEBHOOK_SECRET"] = "test-hmac-secret-for-finance-tests-0123456789"
os.environ["DATABASE_URL"] = "sqlite://"

API_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_DIR.parent))
sys.path.insert(0, str(API_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from shared.auth import create_access_token  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    # Tanpa `with` supaya event startup (memuat alamat layanan dari MySQL) tidak dijalankan.
    yield TestClient(app)
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def finance_manager():
    token = create_access_token({"sub": "EMP-0003", "employee_code": "EMP-0003", "role": "FINANCE_MANAGER"})
    return {"Authorization": f"Bearer {token}"}
