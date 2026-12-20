# Garmahat core. From the repo root: `make -C services/core <target>`.
PY ?= $(shell [ -x ../../.venv/bin/python ] && echo ../../.venv/bin/python || echo python3)
SAM ?= sam
STAGE ?= dev
REGION ?= ap-southeast-2

.PHONY: install test lint cov scenario local routes bundle build deploy seed

install:            ## contracts + core + dev tools into the current Python
	$(PY) -m pip install -q -e '../../contracts[dev]' -e '.[dev]'

test: install lint  ## what CI runs
	$(PY) -m pytest -q

cov:                ## engine modules must stay at 85% or more
	$(PY) -m pytest -q --cov=garmahat_core --cov-report=term-missing

scenario:           ## a mini night in memory; prints the invariants
	$(PY) scripts/scenario.py

local:              ## the real API on http://localhost:8787, in memory, fixture data
	$(PY) scripts/local_api.py

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy

routes:             ## rewrite the API routes in template.yaml after adding an endpoint
	$(PY) scripts/gen_routes.py

# Lambda needs the contracts package and its fixtures next to the code: assemble both, then `sam build`.
bundle:
	rm -rf .sam-src && mkdir -p .sam-src/contracts
	cp -r garmahat_core statemachine template.yaml .sam-src/
	cp -r ../../sim/garmahat_sim ../../sim/scenario_cold_night.json .sam-src/
	cp -r ../../contracts/garmahat_contracts ../../contracts/fixtures .sam-src/
	printf 'pydantic>=2.9,<3\naws-lambda-powertools>=3,<4\ntzdata\n' > .sam-src/requirements.txt
	rmdir .sam-src/contracts
	find .sam-src -name __pycache__ -prune -exec rm -rf {} +

build: bundle
	$(SAM) build --region $(REGION)

deploy: build       ## deploy garmahat-core-$(STAGE) (needs AWS credentials and garmahat-shared-$(STAGE))
	$(SAM) deploy --stack-name garmahat-core-$(STAGE) --region $(REGION) --resolve-s3 \
	  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --no-confirm-changeset \
	  --parameter-overrides Stage=$(STAGE) $(PARAMS)

seed:               ## fixture data and test logins on a deployed stage; safe to repeat
	$(PY) scripts/dev_stack.py --stage $(STAGE) --region $(REGION)
