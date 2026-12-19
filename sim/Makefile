# Garmahat replay (OPS-3, Venkatesh). From the repo root: `make -C sim <target>`.
PY ?= $(shell [ -x ../.venv/bin/python ] && echo ../.venv/bin/python || echo python3)

.PHONY: install test lint night scenario

install:            ## contracts + core (the replay drives core's real API in memory) + sim
	$(PY) -m pip install -q -e '../contracts[dev]' -e '../services/core[dev]' -e '.[dev]'

test: install lint  ## what CI runs (the full night is `make night`)
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy

night:              ## the whole 3-hour night in memory; prints the invariants
	$(PY) -m pytest -q -m slow -s

scenario:           ## regenerate scenario_cold_night.json (seed 42)
	$(PY) -m garmahat_sim.scenario
