# CafeOps: local development, testing and deployment.
# Run `make` or `make help` to list targets.

SHELL         := /bin/bash
.SHELLFLAGS   := -eu -o pipefail -c
.DEFAULT_GOAL := help

TF_DIR   := infra/terraform
VENV     := .venv
COMPOSE  := docker compose
UI_PORT  ?= 8080
TF_OUT    = terraform -chdir=$(TF_DIR) output -raw

# TARGET=emulator (default) deploys to AWS Emulator on 127.0.0.1:9297.
# TARGET=aws deploys to a real account with your normal AWS credentials, and
# Terraform refuses unless that account is listed in TF_VAR_allowed_account_ids.
TARGET ?= emulator

ifeq ($(TARGET),emulator)
# The emulator writes fresh credentials, an AWS config file and a CA bundle here
# on every start. Point the AWS CLI, SDKs and Terraform at them, and drop any real
# credentials from the environment so nothing can reach a real account.
export EMULATOR_HOME := $(CURDIR)/.emulator
export EMULATOR_UID  := $(shell id -u)
export EMULATOR_GID  := $(shell id -g)
EMU_FILES := $(EMULATOR_HOME)/.aws/emulator/9297
export AWS_ENDPOINT_URL                  := https://127.0.0.1:9297
export AWS_SHARED_CREDENTIALS_FILE       := $(EMU_FILES)/emulator_credentials
export AWS_CONFIG_FILE                   := $(EMU_FILES)/config
export AWS_CA_BUNDLE                     := $(EMU_FILES)/ca.pem
export AWS_REGION                        := us-east-1
export AWS_DEFAULT_REGION                := us-east-1
export AWS_EC2_METADATA_DISABLED         := true
export AWS_DISABLE_HOST_PREFIX_INJECTION := true
unexport AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE
# The emulator serves each REST API stage under /_aws/execute-api/<id>/<stage>.
API_URL  = $(AWS_ENDPOINT_URL)/_aws/execute-api/$$($(TF_OUT) api_id)/$$($(TF_OUT) api_stage)
# curl and Python's ssl module need the emulator CA too. Set only on the commands
# that call the API: exported globally, it would break pip and terraform init.
API_TLS  = CURL_CA_BUNDLE="$(AWS_CA_BUNDLE)" SSL_CERT_FILE="$(AWS_CA_BUNDLE)"
API_LABEL = AWS Emulator · $(API_URL)
else ifeq ($(TARGET),aws)
API_URL  = $$($(TF_OUT) api_endpoint)
API_TLS  =
API_LABEL = $(API_URL)
else
$(error TARGET must be emulator or aws, not "$(TARGET)")
endif

.PHONY: help doctor install lint test check up down env logs init plan apply drift destroy deploy seed smoke ui media clean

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

up: ## Build and start AWS Emulator and wait until it is healthy
	@mkdir -p "$(EMULATOR_HOME)" # created here, so Docker does not create it as root
	$(COMPOSE) up -d --build --wait
	@docker exec cafeops-aws-emulator aws-emulator --version | head -1

down: ## Stop AWS Emulator and discard local Terraform state
	$(COMPOSE) down
	@# The emulator keeps nothing between runs, so the local state would be stale.
	rm -f $(TF_DIR)/terraform.tfstate $(TF_DIR)/terraform.tfstate.backup

env: ## Print exports for using the AWS CLI on the emulator: eval "$$(make -s env)"
	@echo 'unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE'
	@for v in AWS_ENDPOINT_URL AWS_SHARED_CREDENTIALS_FILE AWS_CONFIG_FILE AWS_CA_BUNDLE \
	  AWS_REGION AWS_DEFAULT_REGION AWS_EC2_METADATA_DISABLED AWS_DISABLE_HOST_PREFIX_INJECTION; do \
	  echo "export $$v='$${!v}'"; done
	@echo "export CURL_CA_BUNDLE='$(AWS_CA_BUNDLE)'"
	@echo "export API='$(API_URL)'"

logs: ## Follow AWS Emulator logs
	$(COMPOSE) logs -f

init: ## Initialise Terraform
	terraform -chdir=$(TF_DIR) init -input=false

plan: init ## Preview infrastructure changes
	terraform -chdir=$(TF_DIR) plan

apply: init ## Deploy infrastructure (TARGET=emulator by default)
	terraform -chdir=$(TF_DIR) apply -auto-approve -input=false
	@echo "API: $(API_URL)"

drift: init ## Fail if a fresh plan shows any change (run after apply)
	terraform -chdir=$(TF_DIR) plan -detailed-exitcode -input=false

destroy: ## Destroy deployed infrastructure
	terraform -chdir=$(TF_DIR) destroy -auto-approve -input=false

seed: ## Load the sample menu (idempotent)
	$(API_TLS) python3 scripts/seed.py "$(API_URL)"

smoke: ## Run end-to-end smoke tests against the deployed API
	$(API_TLS) bash scripts/smoke.sh "$(API_URL)"

deploy: up apply seed smoke ## Full local run: start, deploy, seed, smoke test

ui: ## Serve the web UI, proxying /api to the deployed API (UI_PORT, default 8080)
	@printf 'window.API_BASE = "/api";\nwindow.API_LABEL = "%s";\n' "$(API_LABEL)" > webui/config.js
	$(API_TLS) python3 scripts/ui_server.py "$(API_URL)" $(UI_PORT)

media: install ## Re-record docs/images from a fresh stack: make down up apply seed media
	@$(VENV)/bin/python -c "import playwright" 2>/dev/null || $(VENV)/bin/pip install -q -r requirements-media.txt
	@printf 'window.API_BASE = "/api";\nwindow.API_LABEL = "%s";\n' "$(API_LABEL)" > webui/config.js
	$(API_TLS) python3 scripts/ui_server.py "$(API_URL)" $(UI_PORT) >/dev/null 2>&1 & ui=$$!; \
	  trap 'kill $$ui' EXIT; \
	  for _ in $$(seq 30); do curl -sf -o /dev/null http://127.0.0.1:$(UI_PORT)/ && break; sleep 1; done; \
	  $(VENV)/bin/python scripts/record_media.py http://localhost:$(UI_PORT)

clean: ## Remove build output, caches and the virtualenv
	rm -rf $(TF_DIR)/.build $(TF_DIR)/.terraform .venv .pytest_cache .ruff_cache .emulator
	rm -f webui/config.js
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
