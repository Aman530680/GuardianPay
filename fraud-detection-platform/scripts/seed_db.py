"""
Seed script: creates one user per role, one merchant, and one API key.
Run inside the api container: python /app/scripts/seed_db.py
"""
import sys
import os

sys.path.insert(0, "/app")

from app.core.database import SessionLocal, engine
from app.core.security import hash_password, generate_api_key
from app.models.models import Base, Merchant, User, ApiKey, ScoreThreshold

SEED_USERS = [
    {"email": "admin@guardianpay.io", "password": "Admin1234!", "full_name": "Admin User", "role": "admin"},
    {"email": "analyst@guardianpay.io", "password": "Analyst1234!", "full_name": "Analyst User", "role": "analyst"},
    {"email": "ml@guardianpay.io", "password": "MlEngineer1234!", "full_name": "ML Engineer", "role": "ml_engineer"},
    {"email": "merchant@guardianpay.io", "password": "Merchant1234!", "full_name": "Merchant User", "role": "merchant"},
]

SEED_MERCHANT = {
    "name": "Acme Payments",
    "email": "acme@guardianpay.io",
    "status": "active",
    "webhook_url": None,
}


def seed():
    db = SessionLocal()
    try:
        # Create merchant
        merchant = db.query(Merchant).filter(Merchant.email == SEED_MERCHANT["email"]).first()
        if not merchant:
            merchant = Merchant(**SEED_MERCHANT)
            db.add(merchant)
            db.flush()
            print(f"[+] Merchant created: {merchant.name} (id={merchant.id})")
        else:
            print(f"[=] Merchant already exists: {merchant.name}")

        # Create users
        for u in SEED_USERS:
            existing = db.query(User).filter(User.email == u["email"]).first()
            if existing:
                print(f"[=] User already exists: {u['email']}")
                continue
            user = User(
                email=u["email"],
                password_hash=hash_password(u["password"]),
                full_name=u["full_name"],
                role=u["role"],
                merchant_id=merchant.id if u["role"] == "merchant" else None,
                is_active=1,
            )
            db.add(user)
            print(f"[+] User created: {u['email']} (role={u['role']})")

        db.flush()

        # Create API key for merchant
        existing_keys = db.query(ApiKey).filter(ApiKey.merchant_id == merchant.id).count()
        if existing_keys == 0:
            full_key, prefix, key_hash = generate_api_key()
            api_key = ApiKey(
                merchant_id=merchant.id,
                key_prefix=prefix,
                key_hash=key_hash,
                name="Default Key",
                is_active=1,
            )
            db.add(api_key)
            print(f"[+] API Key created for merchant. SAVE THIS KEY (shown once):")
            print(f"    {full_key}")
        else:
            print(f"[=] API keys already exist for merchant")

        db.commit()
        print("\n[✓] Seed complete.")
    except Exception as e:
        db.rollback()
        print(f"[!] Seed failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
