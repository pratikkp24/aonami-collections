# Aonami Collections — developer entrypoints
# All commands assume Postgres is up via `make db` (docker compose).

API_DIR := api
WEB_DIR := web
VENV    := $(API_DIR)/.venv
PY      := $(VENV)/bin/python
PIP     := $(VENV)/bin/pip

export DATABASE_URL ?= postgresql+psycopg://aonami:aonami@localhost:5433/aonami_collections
export PROVIDER_MODE ?= mock

.PHONY: help
help:
	@echo "Aonami Collections — make targets:"
	@echo "  make db          Start Postgres (docker compose)"
	@echo "  make db-down     Stop Postgres"
	@echo "  make venv        Create Python venv + install api deps"
	@echo "  make web-install Install web deps"
	@echo "  make migrate     Run alembic migrations to head"
	@echo "  make seed        Seed lender, config, ladders, ~200 accounts"
	@echo "  make simulate    Run 30-day accelerated simulation"
	@echo "  make dev         Run api + worker + web (foreground, needs db)"
	@echo "  make api         Run FastAPI only"
	@echo "  make worker      Run the decision-cycle worker only"
	@echo "  make web         Run the Vite dev server only"
	@echo "  make test        Backend pytest + frontend lint"
	@echo "  make lint        ruff + mypy (api) + eslint + raw-literal check (web)"
	@echo "  make fmt         black + ruff --fix (api) + prettier (web)"

.PHONY: db db-down
db:
	docker compose up -d postgres
	@echo "Waiting for postgres..." && sleep 2
db-down:
	docker compose down

$(VENV):
	python3 -m venv $(VENV)
	$(PIP) install -q --upgrade pip
	$(PIP) install -q -e "$(API_DIR)[dev]"

.PHONY: venv
venv: $(VENV)

.PHONY: web-install
web-install:
	cd $(WEB_DIR) && npm install

.PHONY: migrate
migrate: venv
	cd $(API_DIR) && ../$(VENV)/bin/alembic upgrade head

.PHONY: seed
seed: migrate
	$(PY) -m app.sim.seed

.PHONY: simulate
simulate: migrate
	$(PY) -m app.sim.harness --days 30

.PHONY: train
train: migrate
	$(PY) -m app.ml.train
	$(PY) -m app.ml.scoring

.PHONY: api
api: venv
	cd $(API_DIR) && ../$(VENV)/bin/uvicorn app.main:app --reload --port 8000

.PHONY: worker
worker: venv
	$(PY) -m app.services.worker

.PHONY: web
web:
	cd $(WEB_DIR) && npm run dev

.PHONY: dev
dev: db migrate
	@echo "Starting api (:8000), worker, web (:5173). Ctrl-C to stop all."
	@trap 'kill 0' INT TERM EXIT; \
	( cd $(API_DIR) && ../$(VENV)/bin/uvicorn app.main:app --reload --port 8000 ) & \
	( $(PY) -m app.services.worker ) & \
	( cd $(WEB_DIR) && npm run dev ) & \
	wait

.PHONY: test
test: venv
	cd $(API_DIR) && ../$(VENV)/bin/pytest -q
	cd $(WEB_DIR) && npm run lint

.PHONY: test-engine
test-engine: venv
	cd $(API_DIR) && ../$(VENV)/bin/pytest -q tests/test_engine.py

.PHONY: lint
lint: venv
	cd $(API_DIR) && ../$(VENV)/bin/ruff check app tests && ../$(VENV)/bin/mypy app
	cd $(WEB_DIR) && npm run lint

.PHONY: fmt
fmt: venv
	cd $(API_DIR) && ../$(VENV)/bin/black app tests && ../$(VENV)/bin/ruff check --fix app tests
	cd $(WEB_DIR) && npm run format
