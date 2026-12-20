# OPS-2 shelter seed (Aditya). From the repo root: `make -C data <target>`. `make test` needs no AWS.
# Live targets read PLACE_INDEX and TABLE_* from .env in this folder: cp .env.example .env (git-ignored).
-include .env
export
PY ?= $(shell [ -x ../.venv/bin/python ] && echo ../.venv/bin/python || echo python3)
SNAPSHOT ?= $(lastword $(sort $(wildcard dusib_snapshot_2*.csv)))
NIGHT ?= $(shell $(PY) -c "import datetime as d; print(d.datetime.now(d.timezone(d.timedelta(hours=5, minutes=30))).date())")
.PHONY: install test lint seed build geocode

install:
	$(PY) -m pip install -q pytest ruff mypy boto3 "moto[dynamodb]" pyyaml

test: install lint  ## what CI runs
	$(PY) -m pytest -q tests

lint:
	$(PY) -m ruff check --line-length 120 .
	$(PY) -m mypy --strict --ignore-missing-imports build_seed.py

build:
	@test -n "$(SNAPSHOT)" || (echo "No dusib_snapshot_<date>.csv yet: see CREDITS.md" && exit 1)
	$(PY) build_seed.py $(SNAPSHOT) --night $(NIGHT) $(if $(filter dev,$(ENV)),--allow-unchecked,)

seed: build
	$(PY) load_seed.py

geocode:
	@test -n "$(SNAPSHOT)" || (echo "No dusib_snapshot_<date>.csv yet: see CREDITS.md" && exit 1)
	$(PY) geocode.py $(SNAPSHOT)
