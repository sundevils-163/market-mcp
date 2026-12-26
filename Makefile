.PHONY: lint test build push deploy smoke port-forward list-tools

NAMESPACE ?= home-agents
# The venv from README.md ("Tests") when it exists, else whatever is on PATH.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
RUFF ?= $(if $(wildcard .venv/bin/ruff),.venv/bin/ruff,ruff)
# list-tools: MCP endpoint (start `make port-forward` first) and extra arguments, e.g.
#   make list-tools ARGS=--json
# ARGS is pasted into the shell command; for --call with a JSON --args, run the script directly.
# Credentials come from MARKET_MCP_USER / MARKET_MCP_PASSWORD in the environment only.
MCP_URL ?= http://127.0.0.1:8001/mcp
ARGS ?=

lint:
	$(RUFF) check .

test: lint
	$(PYTHON) -m unittest discover -s tests -v

build:
	deploy/scripts/build.sh

push:
	deploy/scripts/push.sh

deploy:
	NAMESPACE=$(NAMESPACE) deploy/scripts/deploy.sh

smoke:
	NAMESPACE=$(NAMESPACE) deploy/scripts/smoke.sh

port-forward:
	NAMESPACE=$(NAMESPACE) deploy/scripts/port-forward.sh

list-tools:
	$(PYTHON) scripts/list-tools.py --url $(MCP_URL) $(ARGS)
