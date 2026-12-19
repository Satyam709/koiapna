# Garmahat AI (Venkatesh: AI-3 dedup, AI-4 voice, AI-5 report). From the repo root: `make -C services/ai <target>`.
PY ?= $(shell [ -x ../../.venv/bin/python ] && echo ../../.venv/bin/python || echo python3)
SAM ?= sam
STAGE ?= dev
REGION ?= ap-southeast-2

.PHONY: install test lint cov bundle build deploy eval-voice eval-dedup

install:            ## contracts + ai + dev tools into the current Python
	$(PY) -m pip install -q -e '../../contracts[dev]' -e '.[dev]'

test: install lint  ## what CI runs
	$(PY) -m pytest -q

cov:
	$(PY) -m pytest -q --cov=garmahat_ai --cov-report=term-missing

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy

# Lambda needs the contracts package next to the code: assemble both, then `sam build`.
bundle:
	rm -rf .sam-src && mkdir -p .sam-src
	cp -r garmahat_ai template.yaml .sam-src/
	cp -r ../../contracts/garmahat_contracts .sam-src/
	printf 'pydantic>=2.9,<3\naws-lambda-powertools>=3,<4\ntzdata\n' > .sam-src/requirements.txt
	find .sam-src -name __pycache__ -prune -exec rm -rf {} +

build: bundle
	cd .sam-src && $(SAM) build --use-container=false

deploy: build       ## needs the shared stack (garmahat-shared-$(STAGE)) deployed first
	cd .sam-src && $(SAM) deploy --stack-name garmahat-ai-language-$(STAGE) --region $(REGION) \
	  --resolve-s3 --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
	  --parameter-overrides Stage=$(STAGE) $(PARAMS)

eval-voice:         ## golden set: eval/golden/voice_labels.csv (needs AWS)
	$(PY) eval/run_eval.py voice

eval-dedup:         ## golden set: eval/golden/dedup_pairs.csv (needs a Gemini key)
	$(PY) eval/run_eval.py dedup
