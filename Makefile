# CafeOps: local development, testing and deployment.
# Run `make` or `make help` to list targets.

SHELL         := /bin/bash
.SHELLFLAGS   := -eu -o pipefail -c
.DEFAULT_GOAL := help

TF_DIR   := infra/terraform
VENV     := .venv
COMPOSE  := docker compose
UI_PORT  ?= 8080
API_URL   = $$(terraform -chdir=$(TF_DIR) output -raw api_endpoint)

.PHONY: help doctor install lint test check up down logs init plan apply destroy deploy seed smoke ui clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

doctor: ## Check that required tools are installed
	@for tool in docker terraform python3 curl jq; do \
	  if command -v $$tool >/dev/null; then echo "ok       $$tool"; else echo "MISSING  $$tool"; fi; \
	done
	@docker info >/dev/null 2>&1 && echo "ok       docker daemon" || echo "MISSING  docker daemon (is Docker running?)"

# ---------------------------------------------------------------- quality

$(VENV)/.installed: requirements-dev.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r requirements-dev.txt
	@touch $@

install: $(VENV)/.installed ## Create .venv with test and lint tooling

lint: install ## Lint Python (ruff) and check Terraform formatting
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .
	terraform -chdir=$(TF_DIR) fmt -check -recursive

test: install ## Run unit tests (moto, no Docker needed)
	$(VENV)/bin/pytest

check: lint test ## Lint and unit test (what CI runs first)

# ---------------------------------------------------------------- local AWS

up: ## Start LocalStack and wait until it is healthy
	$(COMPOSE) up -d --wait

down: ## Stop LocalStack and discard local Terraform state
	$(COMPOSE) down
	@# LocalStack keeps nothing between runs, so the local state would be stale.
	rm -f $(TF_DIR)/terraform.tfstate $(TF_DIR)/terraform.tfstate.backup

logs: ## Follow LocalStack logs
	$(COMPOSE) logs -f

init: ## Initialise Terraform
	terraform -chdir=$(TF_DIR) init -input=false

plan: init ## Preview infrastructure changes
	terraform -chdir=$(TF_DIR) plan

apply: init ## Deploy infrastructure to LocalStack
	terraform -chdir=$(TF_DIR) apply -auto-approve -input=false
	@echo "API: $(API_URL)"

destroy: ## Destroy deployed infrastructure
	terraform -chdir=$(TF_DIR) destroy -auto-approve -input=false

seed: ## Load the sample menu (idempotent)
	python3 scripts/seed.py "$(API_URL)"

smoke: ## Run end-to-end smoke tests against the deployed API
	bash scripts/smoke.sh "$(API_URL)"

deploy: up apply seed smoke ## Full local run: start, deploy, seed, smoke test

ui: ## Serve the web UI against the deployed API (UI_PORT, default 8080)
	@echo 'window.API_BASE = "'"$(API_URL)"'";' > webui/config.js
	@echo "Open http://localhost:$(UI_PORT)"
	python3 -m http.server $(UI_PORT) --bind 127.0.0.1 --directory webui

clean: ## Remove build output, caches and the virtualenv
	rm -rf $(TF_DIR)/.build $(TF_DIR)/.terraform .venv .pytest_cache .ruff_cache
	rm -f webui/config.js
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
