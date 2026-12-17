# Garmahat contracts. Run from the repo root with `make -C contracts <target>`.
PY ?= $(shell [ -x ../.venv/bin/python ] && echo ../.venv/bin/python || echo python3)
OPENAPI_TS := openapi-typescript@7.13.0
REDOCLY := @redocly/cli@2.94.0
PRISM := @stoplight/prism-cli@5.14.2

.PHONY: install test lint gen check mock ci

install:            ## install the package and dev tools into the current Python
	$(PY) -m pip install -e '.[dev]'

test:               ## every fixture validates, rules and generators behave
	$(PY) -m pytest -q

lint:               ## ruff + mypy --strict
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy

gen:                ## regenerate openapi.yaml, ts/constants.ts and ts/api.d.ts
	$(PY) scripts/build_openapi.py
	npx -y $(OPENAPI_TS) openapi.yaml -o ts/api.d.ts

check:              ## generated files are fresh, OpenAPI lints clean, TS compiles
	$(PY) scripts/build_openapi.py --check
	npx -y $(OPENAPI_TS) openapi.yaml -o /tmp/garmahat-api.d.ts
	diff -q ts/api.d.ts /tmp/garmahat-api.d.ts || (echo "ts/api.d.ts is stale: run make -C contracts gen" && exit 1)
	npx -y $(REDOCLY) lint openapi.yaml
	npx -y -p typescript@5.6.3 tsc -p ts/tsconfig.json

mock:               ## Prism mock of the whole API on http://localhost:4010
	npx -y $(PRISM) mock openapi.yaml -p 4010

ci: test lint check
