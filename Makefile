# Garmahat root Makefile. Each folder owns its own Makefile with at least `test`.
FOLDERS := contracts services/core services/ai services/ai-vision integration web sim data
STAGE ?= dev
REGION ?= ap-southeast-2
SAM ?= sam

.PHONY: venv test lint gen mock deploy-shared lint-infra

venv:                       ## one shared dev virtualenv at .venv with the contracts installed
	python3.12 -m venv .venv
	.venv/bin/pip install -e 'contracts[dev]' cfn-lint

test:                       ## run `make test` in every folder that has a Makefile
	@set -e; for d in $(FOLDERS); do \
	  if [ -f $$d/Makefile ]; then echo "== $$d"; $(MAKE) -C $$d test; fi; \
	done

lint: lint-infra
	$(MAKE) -C contracts lint check

gen:
	$(MAKE) -C contracts gen

mock:                       ## Prism mock of the API on :4010 (for web and sim)
	$(MAKE) -C contracts mock

lint-infra:
	.venv/bin/cfn-lint --ignore-checks W3002 -- infra/shared.yaml services/core/template.yaml services/ai/template.yaml services/ai-vision/template.yaml

deploy-shared:              ## deploy garmahat-shared-$(STAGE) (needs AWS credentials)
	$(SAM) deploy --template-file infra/shared.yaml --stack-name garmahat-shared-$(STAGE) \
	  --region $(REGION) --resolve-s3 --no-fail-on-empty-changeset \
	  --parameter-overrides Stage=$(STAGE) $(PARAMS)
	aws cloudformation describe-stacks --stack-name garmahat-shared-$(STAGE) --region $(REGION) \
	  --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output table
