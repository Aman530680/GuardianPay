import pytest
from tests.conftest import get_token

TXN_PAYLOAD = {
    "user_ref": "user_001",
    "amount": "99.99",
    "currency": "USD",
    "country": "US",
    "payment_method": "card",
    "card_bin": "411111",
    "card_last4": "1111",
    "card_country": "US",
    "ip_address": "1.2.3.4",
}


def _headers(api_key: str, idempotency_key: str) -> dict:
    return {"X-API-Key": api_key, "Idempotency-Key": idempotency_key}


def test_create_transaction(client, seed_data):
    headers = _headers(seed_data["api_key_value"], "idem-001")
    resp = client.post("/v1/transactions", json=TXN_PAYLOAD, headers=headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["user_ref"] == "user_001"
    assert data["status"] == "pending"
    assert data["idempotency_key"] == "idem-001"


def test_idempotency_same_key_returns_original(client, seed_data):
    """Submitting the same Idempotency-Key twice must return the same transaction."""
    headers = _headers(seed_data["api_key_value"], "idem-002")

    resp1 = client.post("/v1/transactions", json=TXN_PAYLOAD, headers=headers)
    assert resp1.status_code == 201
    txn_id = resp1.json()["id"]

    resp2 = client.post("/v1/transactions", json=TXN_PAYLOAD, headers=headers)
    # Second call returns 201 or 200 — either is acceptable; id must match
    assert resp2.json()["id"] == txn_id


def test_idempotency_missing_header(client, seed_data):
    resp = client.post(
        "/v1/transactions",
        json=TXN_PAYLOAD,
        headers={"X-API-Key": seed_data["api_key_value"]},
    )
    assert resp.status_code == 422  # Idempotency-Key header required


def test_transaction_requires_api_key(client, seed_data):
    resp = client.post(
        "/v1/transactions",
        json=TXN_PAYLOAD,
        headers={"Idempotency-Key": "idem-003"},
    )
    assert resp.status_code == 401


def test_get_transaction_by_id(client, seed_data):
    headers = _headers(seed_data["api_key_value"], "idem-004")
    create_resp = client.post("/v1/transactions", json=TXN_PAYLOAD, headers=headers)
    txn_id = create_resp.json()["id"]

    token = get_token(client, "admin")
    resp = client.get(f"/v1/transactions/{txn_id}", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["id"] == txn_id


def test_merchant_cannot_see_other_merchant_transaction(client, seed_data, db):
    """Merchant role is tenant-isolated."""
    from app.core.security import generate_api_key
    from app.models.models import ApiKey, Merchant

    # Create a second merchant
    m2 = Merchant(name="Other Merchant", email="other@merchant.io", status="active")
    db.add(m2)
    db.flush()
    full_key2, prefix2, hash2 = generate_api_key()
    ak2 = ApiKey(merchant_id=m2.id, key_prefix=prefix2, key_hash=hash2, name="k2", is_active=1)
    db.add(ak2)
    db.commit()

    # Create transaction under merchant 2
    headers2 = _headers(full_key2, "idem-m2-001")
    resp = client.post("/v1/transactions", json=TXN_PAYLOAD, headers=headers2)
    assert resp.status_code == 201
    txn_id = resp.json()["id"]

    # Merchant 1 user tries to fetch it
    token = get_token(client, "merchant")
    resp2 = client.get(f"/v1/transactions/{txn_id}", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 403


def test_list_transactions_pagination(client, seed_data):
    api_key = seed_data["api_key_value"]
    for i in range(5):
        client.post(
            "/v1/transactions",
            json=TXN_PAYLOAD,
            headers=_headers(api_key, f"idem-page-{i}"),
        )

    token = get_token(client, "admin")
    resp = client.get(
        "/v1/transactions?page=1&page_size=3",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) <= 3
    assert data["page"] == 1


def test_rbac_analyst_cannot_create_rules(client, seed_data):
    token = get_token(client, "analyst")
    resp = client.post(
        "/v1/admin/rules",
        json={
            "name": "test_rule",
            "rule_type": "amount",
            "conditions": {"field": "amount", "op": "gt", "value": 1000},
            "action": "review",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_rbac_admin_can_create_rules(client, seed_data):
    token = get_token(client, "admin")
    resp = client.post(
        "/v1/admin/rules",
        json={
            "name": "high_amount",
            "rule_type": "amount",
            "conditions": {"field": "amount", "op": "gt", "value": 1000},
            "action": "review",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["name"] == "high_amount"
