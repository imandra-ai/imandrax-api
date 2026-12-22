.PHONY: help
help:  ## Show this help (usage: make help)
	@echo "Usage: make [recipe]"
	@echo "Recipes:"
	@awk '/^[a-zA-Z0-9_.-]+:.*?##/ { \
		helpMessage = match($$0, /## (.*)/); \
		if (helpMessage) { \
			recipe = $$1; \
			sub(/:/, "", recipe); \
			printf "  \033[36m%-22s\033[0m %s\n", recipe, substr($$0, RSTART + 3, RLENGTH); \
		} \
	}' $(MAKEFILE_LIST)

DUNE ?= opam exec -- dune
ROOT := ../..

TEST := $(ROOT)/_build/default/tests/mir-printer-conformance/mir_printer_conformance.exe
PY := uv run --project $(ROOT)/src/py python py_adapter.py
TS := node --experimental-strip-types ts_adapter.ts

.PHONY: test
test: test-spec-py test-spec-ts test-random-agreement  ## Run all tests

.PHONY: test-spec-py
test-spec-py: build  ## Test the Python client against the spec
	@$(TEST) spec py "$(PY)"

.PHONY: test-spec-ts
test-spec-ts: build build-ts  ## Test the TypeScript client against the spec
	@$(TEST) spec ts "$(TS)"

.PHONY: test-random-agreement
test-random-agreement: build build-ts  ## Test that the clients print the same random terms alike
	@$(TEST) agreement py "$(PY)" ts "$(TS)"

.PHONY: build
build:  ## Build the test program
	@$(DUNE) build --no-print-directory ./mir_printer_conformance.exe

.PHONY: build-ts
build-ts:  ## Build the TypeScript client
	@$(MAKE) --no-print-directory -C $(ROOT)/src/ts build >/dev/null
