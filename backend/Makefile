.DEFAULT_GOAL := help

UV := uv
RUFF := $(UV) run ruff
TY := $(UV) run ty
PYTHON_PATHS := src tests
DIR ?= .
BACKEND_URL ?= http://127.0.0.1:8000

.PHONY: help sync run connect projects logout package test lint typecheck format format-check check fix

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*##"; print "Usage: make <target>\n"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  %-15s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

sync: ## Install locked runtime and development dependencies
	$(UV) sync --locked

run: ## Run the backend with auto-reload
	$(UV) run uvicorn backend.main:app --reload

connect: ## Connect DIR read-only; browser approval is remembered
	$(UV) run remote-connect "$(DIR)" --backend "$(BACKEND_URL)"

package: ## Build the Python package
	$(UV) build

test: ## Run the Python unit and integration tests
	$(UV) run pytest -q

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
