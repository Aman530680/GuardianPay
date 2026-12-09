# GuardianPay — Real-Time Fraud Detection Platform

> Scores every payment transaction in real time (p99 < 100 ms), returns approve / review / block, lets analysts review flagged cases, feeds labels back into retraining, and keeps working when components fail.

## Architecture

```mermaid
flowchart LR
    Merchant -->|HTTPS + API Key| Nginx
    Nginx -->|proxy| API["Transaction API\n(FastAPI)"]
    API -->|publish| RP["Redpanda\ntransactions.raw"]
    RP -->|consume| SP["Stream Processor\n(rolling features → Redis)"]
    RP -->|consume| SS["Scoring Service\n(model + rules)"]
    SS -->|read features| Redis
    SS -->|write decision| MySQL
    SS -->|publish| RP2["Redpanda\ntransactions.scored"]
    RP2 -->|consume| Notify["Notification\n(WebSocket + Webhooks)"]
    Notify -->|push| Dashboard["React Dashboard"]
    Dashboard -->|analyst label| API
    API -->|publish| RP3["Redpanda\nlabels.feedback"]
    RP3 -->|consume| Retrain["Retraining Script\n(MLflow)"]
    Retrain -->|register| MLflow
    MLflow -->|canary/shadow| SS
```

## Tech Stack

| Layer | Technology |
|---|---|
| API | Python 3.11, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2 |
| Database | MySQL 8 (InnoDB, CHAR(36) UUIDs, DECIMAL money, JSON columns) |
| Cache / Features | Redis 7 |
| Messaging | Redpanda (Kafka API), aiokafka |
| ML | XGBoost, LightGBM, scikit-learn, SHAP, MLflow, Evidently |
| Frontend | React + Vite + TypeScript, Tailwind, Recharts, React Router |
| Infra | Docker Compose (local), Kubernetes (deploy) |
| Monitoring | Prometheus + Grafana |
| Tests | pytest, Locust |
| CI | GitHub Actions |

## Repository Structure

```
fraud-detection-platform/
├── .env.example
├── .gitignore
├── Makefile
├── README.md
├── docs/
│   ├── design-doc.md
│   ├── api-spec.yaml
│   └── db-schema.md
├── services/
│   ├── api/              ← Modular monolith (auth, txn, review, admin, ml)
│   ├── scoring/          ← Model loader, feature fetcher, rules, circuit breaker
│   └── stream-processor/ ← Rolling feature computation → Redis
├── ml/                   ← Training, drift, explain, notebooks
├── frontend/             ← React + Vite + TypeScript
├── simulator/            ← Configurable TPS load generator
├── infra/
│   ├── docker-compose.yml
│   ├── mysql/init.sql
│   ├── nginx/nginx.conf
│   ├── k8s/
│   └── monitoring/
├── load-tests/           ← Locust files
├── scripts/
│   ├── seed_db.py
│   └── create_topics.sh
└── .github/workflows/ci.yml
```

## Quick Start

### Prerequisites
- Docker Desktop ≥ 24
- Docker Compose v2
- Make (optional but recommended)

### 1. Configure environment

```bash
cp .env.example .env
# Edit .env — change JWT_SECRET_KEY at minimum
```

### 2. Start all services

```bash
make build
make up
```

Or without Make:
```bash
docker compose -f infra/docker-compose.yml --env-file .env up -d --build
```

### 3. Run migrations

```bash
make migrate
```

### 4. Create Kafka topics

```bash
make topics
```

### 5. Seed the database

```bash
make seed
```

Save the API key printed by the seed script — it is shown only once.

### 6. Verify services

| Service | URL |
|---|---|
| API docs | http://localhost:8000/docs |
| API health | http://localhost:8000/health |
| Redpanda Console | http://localhost:8080 |
| MLflow | http://localhost:5000 |
| Grafana | http://localhost:3001 (admin / admin) |
| Prometheus | http://localhost:9090 |

## Running Tests

```bash
make test
# or locally:
cd services/api
pip install -r requirements.txt
pytest tests/ -v
```

## API Usage

### Login
```bash
curl -X POST http://localhost/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@guardianpay.io","password":"Admin1234!"}'
```

### Submit a transaction
```bash
curl -X POST http://localhost/v1/transactions \
  -H "X-API-Key: <your-api-key>" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{
    "user_ref": "user_001",
    "amount": "150.00",
    "currency": "USD",
    "country": "US",
    "payment_method": "card",
    "card_bin": "411111",
    "card_last4": "1111",
    "card_country": "US"
  }'
```

## Seed Credentials

| Role | Email | Password |
|---|---|---|
| admin | admin@guardianpay.io | Admin1234! |
| analyst | analyst@guardianpay.io | Analyst1234! |
| ml_engineer | ml@guardianpay.io | MlEngineer1234! |
| merchant | merchant@guardianpay.io | Merchant1234! |

## Phases

| Phase | Status | Description |
|---|---|---|
| 1 | ✅ | Repo + Compose + API + Auth + Idempotency + Alembic + Tests |
| 2 | ⏳ | ML training + MLflow + model files |
| 3 | ⏳ | Scoring service + rules + circuit breaker |
| 4 | ⏳ | Redpanda streaming + stream processor + DLQ |
| 5 | ⏳ | Simulator |
| 6 | ⏳ | Frontend (all 16 pages) |
| 7 | ⏳ | Review/labeling feedback loop + retraining + drift + canary |
| 8 | ⏳ | Monitoring, load tests, k8s, CI, docs |

## Stopping

```bash
make down   # stops and removes volumes
```
