# Integration tests (OPS-6). From the repo root: `make -C integration <target>`.
PY ?= $(shell [ -x ../.venv/bin/python ] && echo ../.venv/bin/python || echo python3)
STAGE ?= local

.PHONY: install test run

install:
	$(PY) -m pip install -q -e '../contracts[dev]' -e '../services/core[dev]' -r requirements.txt

test: install       ## what CI runs: the suite against the real API, in memory, no AWS
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(MAKE) run STAGE=local

run:                ## STAGE=dev runs against the deployed stack; LIVE_AI=1 once core has AiMode=live
	INTEGRATION_STAGE=$(STAGE) LIVE_AI=$(LIVE_AI) $(PY) -m pytest -v
