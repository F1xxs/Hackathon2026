.DEFAULT_GOAL := help

UV := uv
RUFF := $(UV) run ruff
TY := $(UV) run ty
PYTHON_PATHS := src tests
DIR ?= .
BACKEND_URL ?= http://127.0.0.1:8000
DEBOUNCE_SECONDS ?= 3
IDLE_SECONDS ?= 25
SEED_FILE ?= examples/seed.json
SEED_INDEX_TIMEOUT_SECONDS ?= 120

.PHONY: help sync run seed connect connect-watch projects logout package test test-unit test-integration lint typecheck format format-check check fix

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*##"; print "Usage: make <target>\n"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  %-15s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

sync: ## Install locked runtime and development dependencies
	$(UV) sync --locked

run: ## Run the backend with auto-reload
	$(UV) run uvicorn backend.main:app --reload

seed: ## Provision demo data and index its course materials
	$(UV) run python -m backend.seeder "$(SEED_FILE)" \
		--index-timeout "$(SEED_INDEX_TIMEOUT_SECONDS)"

connect: ## Connect DIR read-only; browser approval is remembered
	$(UV) run remote-connect "$(DIR)" --backend "$(BACKEND_URL)"

connect-watch: ## Connect DIR and review saved changes; configure DEBOUNCE_SECONDS and IDLE_SECONDS
	$(UV) run remote-connect "$(DIR)" --backend "$(BACKEND_URL)" --watch \
		--debounce-seconds "$(DEBOUNCE_SECONDS)" --idle-seconds "$(IDLE_SECONDS)"

package: ## Build the Python package
	$(UV) build

test: ## Run the Python unit and integration tests
	$(UV) run pytest -q

test-unit: ## Run fast tests without a database or server
	$(UV) run pytest tests/unit -q

test-integration: ## Run integration tests (requires TEST_DATABASE_URL)
	$(UV) run pytest tests/integration -q

lint: ## Check Python lint rules
	$(RUFF) check $(PYTHON_PATHS)

typecheck: ## Check Python types
	$(TY) check

format: ## Format Python files
	$(RUFF) format $(PYTHON_PATHS)

format-check: ## Check Python formatting
	$(RUFF) format --check $(PYTHON_PATHS)

projects: ## List remembered local projects
	$(UV) run remote-connect projects --backend "$(BACKEND_URL)"

logout: ## Revoke the saved CLI sign-in for this backend
	$(UV) run remote-connect logout --backend "$(BACKEND_URL)"

check: lint typecheck ## Run lint and type checks

fix: ## Fix lint issues, format Python files, and run checks
	$(RUFF) check --fix $(PYTHON_PATHS)
	$(RUFF) format $(PYTHON_PATHS)
	$(MAKE) check
