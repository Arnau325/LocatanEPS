UV ?= uv
PYTHON := backend/.venv/bin/python
DEPLOY_PYTHON ?= python3

.PHONY: bootstrap api frontend dev deploy test test-e2e check contracts discover collect geography snapshot

bootstrap:
	@test -e .env || (umask 077; set -C; cat .env.example > .env)
	$(UV) sync --project backend --python 3.12 --locked
	npm --prefix frontend ci

api:
	$(PYTHON) scripts/dev.py api

frontend:
	$(PYTHON) scripts/dev.py frontend

dev:
	$(PYTHON) scripts/dev.py all

deploy:
	$(DEPLOY_PYTHON) scripts/deploy.py deploy $(ARGS)

test:
	$(PYTHON) -m pytest -q -c backend/pyproject.toml backend/tests
	npm --prefix frontend test

test-e2e:
	npm --prefix frontend run test:e2e

check:
	$(PYTHON) -m ruff check backend scripts
	$(PYTHON) -m compileall -q backend/app scripts
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck
	npm --prefix frontend run build

contracts:
	env PYTHONPATH=backend $(PYTHON) scripts/export_contracts.py
	npm --prefix frontend run contracts

discover:
	env PYTHONPATH=backend $(PYTHON) scripts/data.py discover $(ARGS)

collect:
	env PYTHONPATH=backend $(PYTHON) scripts/data.py collect $(ARGS)

geography:
	env PYTHONPATH=backend $(PYTHON) scripts/data.py prepare-geography $(ARGS)

snapshot:
	env PYTHONPATH=backend $(PYTHON) scripts/data.py snapshot $(ARGS)
