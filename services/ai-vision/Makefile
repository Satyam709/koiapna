# Garmahat AI vision (Aditya: AI-1 item check, AI-2 triage + blur, AI-6 replay cache).
# From the repo root: `make -C services/ai-vision <target>`. `make test` needs no AWS and no .env.
# Live targets read settings from .env in this folder: cp .env.example .env (git-ignored).
-include .env
export
# Git Bash on Windows rewrites values starting with / (like the SSM name) into C:/Program Files/Git/...
export MSYS_NO_PATHCONV := 1
export MSYS2_ARG_CONV_EXCL := *
PY ?= $(shell [ -x ../../.venv/bin/python ] && echo ../../.venv/bin/python || echo python3)
ifeq ($(OS),Windows_NT)
SAM ?= sam.cmd
endif
SAM ?= sam
STAGE ?= dev
REGION ?= ap-southeast-2
# The team stack: garmahat-ai-vision-dev creates garmahat-ai-{item-check,triage,blur}-dev, the names core calls.
# Your own test stack: make deploy STACK=garmahat-ai-<you>-dev STACK_SUFFIX=-<you>-dev
STACK ?= garmahat-ai-vision-$(STAGE)
STACK_SUFFIX ?= -$(STAGE)

.PHONY: install test lint check-env check-ai build deploy eval-items eval-triage test-live

install:            ## Lambda + dev dependencies into the current Python (contracts come from ../../contracts)
	$(PY) -m pip install -q -r requirements-dev.txt

test: install lint  ## what CI runs: offline, fake credentials, stubbed AWS
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy garmahat_vision handlers

# Fails fast, naming each value still missing or left as a placeholder in .env.
check-env:
	@test -f .env || (echo "No .env: cp .env.example .env in services/ai-vision and fill it in" && exit 1)
	@missing=""; for v in AWS_DEFAULT_REGION RAW_BUCKET MEDIA_BUCKET CACHE_BUCKET NOVA_MODEL_ID; do \
	  eval "val=\$$$$v"; case "$$val" in ""|PASTE_*) missing="$$missing $$v";; esac; done; \
	if [ "$$AI_PROVIDER" = "gemini" ]; then for v in GEMINI_API_KEY_PARAM GEMINI_MODEL; do \
	  eval "val=\$$$$v"; case "$$val" in ""|PASTE_*) missing="$$missing $$v";; esac; done; fi; \
	if [ "$$AI_PROVIDER" = "openrouter" ] && [ -z "$$OPENROUTER_API_KEY_PARAM" ]; then missing="$$missing OPENROUTER_API_KEY_PARAM"; fi; \
	case "$$AWS_ACCESS_KEY_ID$$AWS_SECRET_ACCESS_KEY" in *PASTE_*) missing="$$missing AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY (or delete them to use aws login)";; esac; \
	if [ -n "$$missing" ]; then echo "Fill these in .env:$$missing"; exit 1; fi
	@aws sts get-caller-identity --query Arn --output text || (echo "No AWS credentials: run aws login, or fill the keys in .env" && exit 1)

# Evals and test-live call the AI from this machine: with a GEMINI_API_KEY or OPENROUTER_API_KEY in .env they need no AWS,
# except eval-triage, which always re-checks the blur with Rekognition.
check-ai:
	@test -f .env || (echo "No .env: cp .env.example .env in services/ai-vision and fill it in" && exit 1)
	@if [ "$$AI_PROVIDER" = "gemini" ] && [ -n "$$GEMINI_API_KEY" ]; then echo "Gemini: using GEMINI_API_KEY from .env"; \
	elif [ "$$AI_PROVIDER" = "openrouter" ] && [ -n "$$OPENROUTER_API_KEY" ]; then echo "OpenRouter: using OPENROUTER_API_KEY from .env"; \
	else $(MAKE) --no-print-directory check-env; fi

# SAM packages only CodeUri (this folder), so copy the contracts in for the build and remove
# them after, so a stale copy never shadows ../../contracts in local tests. No Docker needed:
# sam build fetches the Linux wheels for Pillow and pydantic-core itself.
build:
	rm -rf garmahat_contracts && cp -r ../../contracts/garmahat_contracts .
	$(SAM) build; status=$$?; rm -rf garmahat_contracts; exit $$status

deploy: check-env build
	$(SAM) deploy --stack-name $(STACK) --region $(REGION) --capabilities CAPABILITY_IAM --resolve-s3 \
	  --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides \
	  Suffix=$(STACK_SUFFIX) RawBucket=$(RAW_BUCKET) MediaBucket=$(MEDIA_BUCKET) \
	  CacheBucket=$(CACHE_BUCKET) AiMode=$(AI_MODE) NovaModelId=$(NOVA_MODEL_ID) \
	  AiProvider=$(AI_PROVIDER) GeminiModel=$(GEMINI_MODEL) GeminiKeyParam=$(GEMINI_API_KEY_PARAM) \
	  $(if $(OPENROUTER_API_KEY_PARAM),OpenRouterKeyParam=$(OPENROUTER_API_KEY_PARAM)) \
	  $(if $(OPENROUTER_MODELS),OpenRouterModels=$(OPENROUTER_MODELS)) \
	  $(if $(OPENROUTER_FACE_MODELS),OpenRouterFaceModels=$(OPENROUTER_FACE_MODELS))

eval-items: check-ai
	$(PY) eval/run_eval.py items eval/golden/items

eval-triage: check-ai
	$(PY) eval/run_eval.py triage eval/golden/triage

test-live: check-ai  # blurs a real face, then looks again: must find none (Rekognition: none above 90)
	GARMAHAT_LIVE=1 $(PY) -m pytest -q tests/test_blur.py -k detectable_after
