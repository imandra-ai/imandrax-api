
DUNE_OPTS?=
DUNE?=opam exec -- dune

build:
	$(DUNE) build @install $(DUNE_OPTS)

clean:
	$(DUNE) clean

test:
	$(DUNE) runtest $(DUNE_OPTS)

test-twine-conformance:
	@$(MAKE) -k --no-print-directory -C tests/twine-conformance test

test-mir-printer-conformance:
	@$(MAKE) -k --no-print-directory -C tests/mir-printer-conformance test

test-autopromote:
	$(DUNE) runtest $(DUNE_OPTS) --auto-promote

doc:
	$(DUNE) build $(DUNE_OPTS) @doc

format:
	$(DUNE) build @fmt --auto-promote

check-format:
	$(DUNE) build $(DUNE_OPTS) @fmt --ignore-promoted-rules

genproto:
	FORCE_GENPROTO=true $(DUNE) build @genproto --auto-promote --root=.

genpython:
	@make -s	install-go-protobuf-plugin -C src/py
	#make genpython -C src/py/imandrax_api/lib/ --debug
	@make -s genpython -C src/py/imandrax_api/lib/
	@make -s genpython -C src/py/imandrax_api/bindings/

genrust:
	@make -s genrust -C src/rust/lib
	# @make -s genrust -C src/rust/lib/ --debug

gents:
	@make -s gents -C src/ts/lib/
	@make -s tsproto -C src/ts

build-ts: gents
	@make -C src/ts build

genlib: gents genpython genrust

test-docker-4.14:
	docker build . -f dep/Dockerfile.4.14 --network=host

test-docker-5.2:
	docker build . -f dep/Dockerfile.5.2 --network=host

build-dev:
	$(DUNE) build @install @runtest $(DUNE_OPTS) --workspace=dune-workspace.dev

pull-rust-twine:
	git subtree pull --prefix src/rust/lib/twine/ twine-origin main

build-python:
	make -C src/py build

publish-python:
	make -C src/py publish

list-python-artifacts:
	make -C src/py list-artifacts

lint:
	$(DUNE) build @lint --auto-promote

WATCH?= @check @runtest
watch:
	$(DUNE) build $(DUNE_OPTS) -w $(WATCH)

## handle vendored deps

update-submodules:
	git submodule update --init

opam-pin-submodules: update-submodules

opam-install-deps: update-submodules
	opam install . --deps-only

opam-install-test-deps: update-submodules
	opam install . --deps-only -t

bump-api-version:
	@v="$(shell expr $$(cat src/core/API_TYPES_VERSION) + 1)"; \
	echo "bumping version to $$v"; \
	echo $$v > src/core/API_TYPES_VERSION; \
	echo "let version = \"v$$v"\" > src/core/version_.ml; \
    echo "api_types_version = 'v$$v'" > src/py/imandrax_api/api_types_version.py; \
    sed "s/version = \"0.[0-9.]*\"/version = \"0.$$v\"/" -i src/py/pyproject.toml; \
	sed "s/(version 0.[0-9.]*/(version 0.$$v/" -i dune-project; \
	sed "s/version: \"0.[0-9.]*/version: \"0.$$v/" -i *.opam
