import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import hash_password, generate_api_key
from app.main import app
from app.models.models import ApiKey, Merchant, ScoreThreshold, User

TEST_DB_URL = "sqlite:///:memory:"

engine_test = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine_test, autocommit=False, autoflush=False)


@pytest.fixture(scope="function")
def db():
    Base.metadata.create_all(bind=engine_test)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine_test)


@pytest.fixture(scope="function")
def client(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def seed_data(db):
    """Creates a merchant, users for each role, and an API key."""
    merchant = Merchant(
        name="Test Merchant",
        email="test@merchant.io",
        status="active",
    )
    db.add(merchant)
    db.flush()

    users = {}
    for role in ["admin", "analyst", "ml_engineer", "merchant"]:
        user = User(
            email=f"{role}@test.io",
            password_hash=hash_password("Password123!"),
            full_name=f"Test {role.title()}",
            role=role,
            merchant_id=merchant.id if role == "merchant" else None,
            is_active=1,
        )
        db.add(user)
        db.flush()
        users[role] = user

    full_key, prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        merchant_id=merchant.id,
        key_prefix=prefix,
        key_hash=key_hash,
        name="Test Key",
        is_active=1,
    )
    db.add(api_key)

    threshold = ScoreThreshold(
        merchant_id=None,
        review_above=0.5,
        block_above=0.8,
    )
    db.add(threshold)
    db.commit()

    return {
        "merchant": merchant,
        "users": users,
        "api_key_value": full_key,
    }


def get_token(client, role: str) -> str:
    resp = client.post("/auth/login", json={"email": f"{role}@test.io", "password": "Password123!"})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]
