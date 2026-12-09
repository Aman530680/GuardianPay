.PHONY: up down build logs ps migrate seed test lint fmt

up:
	docker compose -f infra/docker-compose.yml --env-file .env up -d

down:
	docker compose -f infra/docker-compose.yml --env-file .env down -v

build:
	docker compose -f infra/docker-compose.yml --env-file .env build

logs:
	docker compose -f infra/docker-compose.yml --env-file .env logs -f

ps:
	docker compose -f infra/docker-compose.yml --env-file .env ps

migrate:
	docker compose -f infra/docker-compose.yml --env-file .env exec api alembic upgrade head

seed:
	docker compose -f infra/docker-compose.yml --env-file .env exec api python /app/scripts/seed_db.py

test:
	docker compose -f infra/docker-compose.yml --env-file .env exec api pytest tests/ -v

lint:
	docker compose -f infra/docker-compose.yml --env-file .env exec api ruff check app/

fmt:
	docker compose -f infra/docker-compose.yml --env-file .env exec api ruff format app/

topics:
	docker compose -f infra/docker-compose.yml --env-file .env exec redpanda bash /scripts/create_topics.sh

shell-api:
	docker compose -f infra/docker-compose.yml --env-file .env exec api bash

shell-db:
	docker compose -f infra/docker-compose.yml --env-file .env exec mysql mysql -u fraud_user -pfraud_pass fraud_detection
