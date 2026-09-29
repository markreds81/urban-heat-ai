SHELL := /bin/bash
.DEFAULT_GOAL := dev

.PHONY: setup dev

# Run once, and again whenever backend dependencies change.
setup: backend/.env
	@test -x .venv/bin/python || python3 -m venv .venv
	.venv/bin/python -m pip install -r backend/requirements-dev.txt

# Preserve any existing local configuration.
backend/.env:
	cp backend/.env.example backend/.env

# Run from the repository root with Docker Desktop already running.
dev: backend/.env
	@test -x .venv/bin/uvicorn || { echo "Run make setup first."; exit 1; }
	@echo "Starting PostgreSQL/PostGIS..."
	docker compose up -d --wait db
	@echo "Starting FastAPI at http://127.0.0.1:8000/docs"
	@set -a; source backend/.env && set +a && exec .venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000
