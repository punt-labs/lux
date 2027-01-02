LUX_SOURCES = --namespace punt_lux src/punt_lux packages/punt-lux-client/src/punt_lux
SERVICE_ROOT = packages/punt-service/src/punt_service
SERVICE_SOURCES = --namespace punt_service $(SERVICE_ROOT)
FILES_SOURCES = --namespace punt_lux_files packages/punt-lux-files/src/punt_lux_files
TEST_APPLET_SOURCES = --namespace punt_lux_test packages/punt-lux-test/src/punt_lux_test
PYTHON_SOURCES = src packages

.PHONY: sync-workspace-version

.PHONY: help test test-integration test-e2e test-e2e-gui test-slow snapshot-parity snapshot-record lint type check check-oo update-oo check-suppressions update-suppressions check-coupling update-coupling check-plugin-surface report format build install clean depot fuzz prob prfaq clean-tex font-test restart reload prove-reaping

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-12s %s\n", $$1, $$2}'

sync-workspace-version: ## Synchronize member versions and exact pins after the release root bump
	uv run --no-sync python -m tools.workspace_version $(VERSION)
	uv lock

test: ## Run tests — tier 1 unit only (excludes slow, integration, e2e)
	uv run --extra display pytest

.PHONY: check-board
check-board: ## Test the native and Textual examples without adding a runtime dependency
	uv run --locked --extra display --with textual==8.2.8 python -m pytest examples/three-in-a-row
	uv run --locked --extra display --with textual==8.2.8 python -m mypy --strict examples/three-in-a-row

test-integration: ## Run integration tests (tier 2, requires no display)
	# Run real PTY forks in a fresh process: the Hub and WebSocket tests
	# start native threads that can outlive their Python worker threads.
	uv run --extra display pytest -m integration tests/pty
	uv run --extra display pytest -m integration --ignore=tests/pty

test-e2e: ## Run end-to-end tests that need no GUI window (tier 3, CI-safe)
	uv run --extra display pytest -m 'e2e and not gui'

test-e2e-gui: ## Run end-to-end tests that spawn a real ImGui window (tier 3, local only)
	uv run --extra display pytest -m 'e2e and gui'

test-slow: ## Run the isolated slow / timing-sensitive tests (excluded from the default gate)
	uv run --extra display pytest -m slow

snapshot-parity: ## Replay the characterization corpus — every snapshot must match
	uv run --extra display pytest tests/characterization/ -v

snapshot-record: ## Rebuild the characterization corpus (overwrites snapshots/)
	uv run --extra display python -m tests.characterization.build_corpus

.PHONY: check-comments check-docstrings build-api-docs

lint: check-comments check-docstrings ## Lint and format check
	uv run --extra display ruff check .
	uv run --extra display ruff format --check .
	npx markdownlint-cli2 "**/*.md" "#node_modules"
	scripts/check-plugin-surface.sh

check-comments: ## Reject commented-out code and tracker references in Python prose
	uv run --locked ruff check --select ERA001 .
	uv run --locked python tools/check_python_docs.py comments $(PYTHON_SOURCES) tests tools scripts plugin typings

check-docstrings: ## Check public Python docstrings and documented argument names
	# Griffe checks exported class and member presence; Ruff checks their style.
	uv run --locked ruff check --select D,D401 --ignore D101,D102,D105,D106,D107,D417 $(PYTHON_SOURCES)
	for source in $(PYTHON_SOURCES); do uv run --locked python tools/check_python_docs.py docstrings "$$source" || exit $$?; done
	uv run --locked python tools/check_python_docs.py public src/

build-api-docs: ## Build and verify the generated Python API reference
	UV_NO_SYNC=false UV_PROJECT_ENVIRONMENT=.tmp/docs-venv uv run --locked --only-group docs mkdocs build --strict
	uv run --locked python tools/check_python_docs.py api .tmp/api-site/objects.inv

type: ## Type check with mypy and pyright
	uv run --extra display mypy $(PYTHON_SOURCES) tests/
	npx pyright --warnings $(PYTHON_SOURCES) tests/

DESIGN_BASE ?= origin/main

.PHONY: design-shadow

design-shadow: ## Report advisory design changes; never part of check
	uv run --extra display oo-ratchet design diff $(LUX_SOURCES) --base-ref "$(DESIGN_BASE)"

.PHONY: check-plugins format-plugins check-plugin-pi lock-plugin-pi test-plugin-bundles test-plugin-pi
lock-plugin-pi:
	npm --prefix plugins/pi install --package-lock-only --ignore-scripts --no-audit --no-fund

.PHONY: pi-plugin-deps
pi-plugin-deps:
	npm --prefix plugins/pi ci --ignore-scripts --no-audit --no-fund --prefer-offline

check-plugin-pi: opencode-plugin-deps pi-plugin-deps
	$(MAKE) verify-plugin-pi

.PHONY: verify-plugin-pi
verify-plugin-pi:
	npm --prefix plugins/pi run check

test-plugin-pi:
	npm --prefix plugins/pi run coverage

.PHONY: test-pi-connection
test-pi-connection:
	node --experimental-strip-types --test plugins/pi/connection.test.ts

.PHONY: test-plugin-transport
test-plugin-transport:
	node --experimental-strip-types --test plugins/opencode/test/transport.test.ts

.PHONY: test-pi-installed
test-pi-installed: test-plugin-bundles pi-plugin-deps ## Test a fresh Pi archive with a private Hub and model
	npm --prefix plugins/pi run test:installed

test-plugin-bundles:
	uv run --locked node --test plugins/test/bundle.test.mjs

.PHONY: check-plugin-opencode
check-plugins: check-plugin-pi check-plugin-opencode ## Verify native packages, scripts, types, lint, formatting and coverage

.PHONY: opencode-plugin-deps
opencode-plugin-deps:
	npm --prefix plugins/opencode ci --ignore-scripts --no-audit --no-fund --prefer-offline

check-plugin-opencode: opencode-plugin-deps
	$(MAKE) verify-plugin-opencode

.PHONY: verify-plugin-opencode
verify-plugin-opencode:
	npm --prefix plugins/opencode run check
	npm --prefix plugins/opencode run coverage
	node --test plugins/test/probe.test.mjs

.PHONY: format-plugin-pi
format-plugin-pi:
	npm --prefix plugins/pi run format

format-plugins: format-plugin-pi ## Apply the pinned formatter to hand-written TypeScript and JavaScript
	npm --prefix plugins/opencode run format

check: check-oo check-coupling check-suppressions check-layers lint type check-plugins check-board test-pi-installed test ## Run all quality gates; model checks run separately (make check-models)
ifneq ($(wildcard packages/lux-trust/go.mod),)
check: go-lint go-test
endif

lint: check-installer

.PHONY: check-installer go-tools go-lint go-test go-build go-release-binaries
check-installer: ## Check the portable installer
	shellcheck --shell=sh install.sh

GOLANGCI_LINT_VERSION := v2.13.1
GOLANGCI_LINT := $(CURDIR)/.tmp/golangci-lint-$(GOLANGCI_LINT_VERSION)
GO_LINT_TOOLCHAIN = $(shell awk '$$1 == "go" { sub(/\r$$/, "", $$2); print "go" $$2; exit }' packages/lux-trust/go.mod)
GO_VERSION ?= $(or $(shell git describe --tags --always 2>/dev/null | sed 's/^v//'),dev)

go-tools: ## Install the pinned, checksum-verified Go linter
	@set -eu; \
	if [ -x "$(GOLANGCI_LINT)" ]; then exit 0; fi; \
	os=$$(uname -s | tr '[:upper:]' '[:lower:]'); \
	arch=$$(uname -m); \
	case "$$arch" in x86_64) arch=amd64;; aarch64) arch=arm64;; esac; \
	case "$$os/$$arch" in darwin/arm64|darwin/amd64|linux/arm64|linux/amd64) ;; *) echo 'Unsupported linter platform' >&2; exit 1;; esac; \
	version=$(GOLANGCI_LINT_VERSION); \
	name=golangci-lint-$${version#v}-$$os-$$arch; \
	archive=$$name.tar.gz; \
	base=https://github.com/golangci/golangci-lint/releases/download/$$version; \
	mkdir -p .tmp; \
	stage=$$(mktemp -d .tmp/golangci-lint.XXXXXXXX); \
	trap 'rm -rf "$$stage"' EXIT; \
	curl --proto '=https' --proto-redir '=https' -fsSL "$$base/$$archive" -o "$$stage/$$archive"; \
	curl --proto '=https' --proto-redir '=https' -fsSL "$$base/golangci-lint-$${version#v}-checksums.txt" -o "$$stage/checksums.txt"; \
	line=$$(awk -v name="$$archive" '$$2 == name { print; ++count } END { if (count != 1) exit 1 }' "$$stage/checksums.txt"); \
	(cd "$$stage" && printf '%s\n' "$$line" | shasum -a 256 -c -); \
	tar -xzf "$$stage/$$archive" -C "$$stage"; \
	mv "$$stage/$$name/golangci-lint" "$(GOLANGCI_LINT)"

go-lint: go-tools ## Lint and check formatting in the standalone Go module
	cd packages/lux-trust && GOTOOLCHAIN="$(GO_LINT_TOOLCHAIN)" "$(GOLANGCI_LINT)" run --config ../../.golangci.yml ./...
	cd packages/lux-trust && GOTOOLCHAIN="$(GO_LINT_TOOLCHAIN)" "$(GOLANGCI_LINT)" fmt --config ../../.golangci.yml --diff

go-test: ## Race-test the standalone Go module and report statement coverage
	go -C packages/lux-trust test -race -count=1 -covermode=atomic -coverprofile=coverage.out ./...
	go -C packages/lux-trust tool cover -func=coverage.out

go-build: ## Build a local lux-trust binary
	mkdir -p packages/lux-trust/dist
	CGO_ENABLED=0 go -C packages/lux-trust build -ldflags="-X main.version=$(GO_VERSION)" -o dist/lux-trust ./cmd/lux-trust

go-release-binaries: ## Build and checksum the four lux-trust release binaries
	@set -eu; \
	mkdir -p packages/lux-trust/dist/release; \
	for os in darwin linux; do \
	  for arch in arm64 amd64; do \
	    CGO_ENABLED=0 GOOS=$$os GOARCH=$$arch go -C packages/lux-trust build \
	      -ldflags="-s -w -X main.version=$(GO_VERSION)" \
	      -o "dist/release/lux-trust-$$os-$$arch" ./cmd/lux-trust; \
	  done; \
	done
	cd packages/lux-trust/dist/release && shasum -a 256 lux-trust-darwin-arm64 lux-trust-darwin-amd64 lux-trust-linux-arm64 lux-trust-linux-amd64 > checksums.txt

.PHONY: check-models check-room-models check-hub-connections-model
check-hub-connections-model: ## Check Hub inventory ownership, reconnect, selection and disconnect
	$(require_probcli)
	PROBCLI="$(PROBCLI)" bash scripts/models/verify_hub_connections.sh

check-models: check-hub-connections-model

check-room-models: ## Check Room placement, access, peer discovery, links and board repair
	$(require_probcli)
	PROBCLI="$(PROBCLI)" bash scripts/models/verify_rooms_model.sh
	PROBCLI="$(PROBCLI)" bash scripts/models/verify_room_mesh_model.sh
	$(MAKE) fuzz SPEC=docs/specs/room_link.tex
	python3 tests/hub/mesh/link/check_model.py "$(PROBCLI)"

check-models: check-room-models ## Type-check and model-check Rooms, readiness, display lifecycle, registry lifecycle, frame visibility, terminal, terminal tunnel, terminal input hold, client calls, retry tokens, late-Display grace, commit-on-idle reconciliation, OpenCode sessions and fidelity mutants
	PROBCLI="$(PROBCLI)" scripts/models/verify_readiness_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_display_lifecycle_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_peripheral_registry_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_frame_visibility_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_terminal_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_terminal_relay_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_terminal_tunnel_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_terminal_input_hold_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_client_calls_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_new_tokens_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_late_display_grace_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_commit_on_idle_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_opencode_sessions_model.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_inbox_notices.sh
	PROBCLI="$(PROBCLI)" scripts/models/verify_opencode_wake.sh

# CI compares PRs with their merge base and pushes to main with the pre-push
# tip (github.event.before). Without BASE_REF, the package resolves the merge
# base of origin/main and HEAD. Keep the explicit push base: comparing the
# freshly fetched main tip to itself would silently check an empty range.
check-oo: ## OO ratchet — must improve over baseline, never regress
	uv run --extra display oo-ratchet oo check $(LUX_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet oo check $(SERVICE_SOURCES) --allow-no-improvement $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet oo check $(FILES_SOURCES) --allow-no-improvement $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet oo check $(TEST_APPLET_SOURCES) --allow-no-improvement $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)

update-oo: ## Update OO baseline after improvements (stage .punt-labs/oo-ratchet/oo-baseline.json and .punt-labs/oo-ratchet/oo-audit.jsonl)
	uv run --extra display oo-ratchet oo update $(LUX_SOURCES)
	uv run --extra display oo-ratchet oo update $(SERVICE_SOURCES)
	uv run --extra display oo-ratchet oo update $(FILES_SOURCES)
	uv run --extra display oo-ratchet oo update $(TEST_APPLET_SOURCES)

check-suppressions: ## Suppression ratchet — count must not increase
	uv run --extra display oo-ratchet suppressions check $(LUX_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet suppressions check $(SERVICE_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet suppressions check $(FILES_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)
	uv run --extra display oo-ratchet suppressions check $(TEST_APPLET_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF) --require-base,)

update-suppressions: ## Update suppression baseline
	uv run --extra display oo-ratchet suppressions update $(LUX_SOURCES)
	uv run --extra display oo-ratchet suppressions check $(SERVICE_SOURCES)
	uv run --extra display oo-ratchet suppressions check $(FILES_SOURCES)
	uv run --extra display oo-ratchet suppressions check $(TEST_APPLET_SOURCES)

check-plugin-surface: ## Verify the plugin/ surface resolves entirely inside itself
	scripts/check-plugin-surface.sh

check-layers: ## Layer ratchet — reject new violations and stale baseline entries
	uv run --extra display python -m tools.layer_contract $(if $(BASE_REF),--base-ref $(BASE_REF),)

update-layers: ## Shrink the layer baseline after removing violating import edges
	uv run --extra display python -m tools.layer_contract --update $(if $(BASE_REF),--base-ref $(BASE_REF),)

.PHONY: check-layers update-layers

demo-class: ## Classify this branch's committed changes for the demo gate (interactive / rendering / exempt)
	uv run --extra display python -m tools.demo_class $(if $(BASE_REF),--base-ref $(BASE_REF),)

.PHONY: demo-class

# Isolated stack on a virtual X screen; never touches the operator's Hub or Display.
# No ARGS starts it. Subcommands: stop status show inspect scenes events screenshot
# click click-element key (see docs/demo-stack.md).
demo-stack: ## Start an isolated Hub+Display on Xvfb; ARGS="<subcommand> ..." for show/inspect/scenes/events/screenshot/click/click-element/key/stop
	uv run --extra display python -m tools.demo_stack $(ARGS)

.PHONY: demo-stack

check-coupling: ## Coupling ratchet — must not regress against .punt-labs/oo-ratchet/coupling-baseline.json
	uv run --extra display oo-ratchet coupling check $(LUX_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF),)
	uv run --extra display oo-ratchet coupling check $(SERVICE_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF),)
	uv run --extra display oo-ratchet coupling check $(FILES_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF),)
	uv run --extra display oo-ratchet coupling check $(TEST_APPLET_SOURCES) $(if $(BASE_REF),--base-ref $(BASE_REF),)

update-coupling: ## Update coupling baseline
	uv run --extra display oo-ratchet coupling update $(LUX_SOURCES)
	uv run --extra display oo-ratchet coupling update $(SERVICE_SOURCES)
	uv run --extra display oo-ratchet coupling update $(FILES_SOURCES)
	uv run --extra display oo-ratchet coupling update $(TEST_APPLET_SOURCES)

export FILES REASON
bless-coupling: override FILES := $(value FILES)
bless-coupling: override REASON := $(value REASON)
bless-coupling: ## Bounded coupling bless (FILES=src/punt_lux/a.py,src/punt_lux/b.py REASON="explanation")
	@test -n "$$FILES" || { echo "FILES is required" >&2; exit 1; }; \
	set -f; status=0; IFS=,; for file in $$FILES; do \
		case "/$$file" in \
			*/$(SERVICE_ROOT)/*) set -- $(SERVICE_SOURCES) ;; \
			*/packages/punt-lux-files/*) set -- $(FILES_SOURCES) ;; \
			*/packages/punt-lux-test/*) set -- $(TEST_APPLET_SOURCES) ;; \
			*) set -- $(LUX_SOURCES) ;; \
		esac; \
		uv run --extra display oo-ratchet coupling rebaseline "$$@" --file "$$file" --reason "$$REASON" || status=1; \
	done; exit $$status

.PHONY: bless-coupling

report: ## Full diagnostics (OO score + all checks, no fail-fast)
	-uv run --extra display oo-ratchet oo show $(LUX_SOURCES) --per-file
	-uv run --extra display oo-ratchet design list $(LUX_SOURCES)
	-uv run --extra display python tools/layer_contract.py
	-uv run --extra display mypy $(PYTHON_SOURCES) tests/
	-uv run --extra display ruff format --check .
	-uv run --extra display ruff check --preview --select PLR6301,PLR0913,UP035,UP040,UP007,N,I,SIM,S101 .
	-npx pyright --warnings $(PYTHON_SOURCES) tests/
	-uv run --extra display pytest
	@echo "Report complete."

format: ## Auto-format code
	uv run ruff format .
	uv run ruff check --fix .

build: ## Build wheel and sdist
	uv run --locked python tools/opencode_release.py
	rm -rf dist/
	uv build --all-packages
	uvx twine check dist/*

# Reinstall only this workspace's four packages. Replacing the whole tool
# environment (--force) makes macOS Gatekeeper rescan every third-party native
# library on first load, about a second each, and leaves no bytecode; the
# Display then misses the restart readiness window.
#
# Without --force, uv does not guarantee removal of entry points or dependencies
# left by an earlier install when the --with set or a pin changes. If a renamed
# or dropped entry point lingers, run `uv tool uninstall punt-lux` once and then
# `make install` to get a clean tool environment.
# A private tool build must never replace the normal user's registration.
REFRESH_OPENCODE = $(if $(or $(UV_TOOL_DIR),$(UV_TOOL_BIN_DIR)),,$(if $(wildcard $(HOME)/.local/share/punt-labs/lux/registrations/opencode),yes))
install: build ## Build and install locally (with display extras)
	@if [ "$(REFRESH_OPENCODE)" = yes ]; then \
		command -v opencode >/dev/null || { echo 'OpenCode must be on PATH to refresh its plugin. No wheels installed.' >&2; exit 1; }; \
	fi
	uv tool install --compile-bytecode \
		--reinstall-package punt-lux \
		--reinstall-package punt-lux-client \
		--reinstall-package punt-service \
		--reinstall-package punt-lux-files \
		--find-links dist/ \
		--with-executables-from punt-lux-files \
		--with "$$(ls dist/punt_lux_files-*.whl)" \
		--with "$$(ls dist/punt_lux_client-*.whl)" \
		--with "$$(ls dist/punt_service-*.whl)" \
		"$$(ls dist/punt_lux-*.whl)[display]"
	@if [ "$(REFRESH_OPENCODE)" = yes ]; then \
		bin=$$(uv tool dir --bin) && "$$bin/lux" install --plugins opencode --non-interactive || \
		{ echo 'Lux wheel installed, but OpenCode registration failed. Resolve the error and retry the target before restarting services.' >&2; exit 1; }; \
	elif [ -f "$$HOME/.local/share/punt-labs/lux/registrations/opencode" ]; then \
		echo 'Custom uv tool directory: kept the existing registration. Run make install-opencode to update it explicitly.' >&2; \
	fi

.PHONY: install-opencode
install-opencode: REFRESH_OPENCODE := yes
install-opencode: install ## Install the local wheels and register Lux with OpenCode

restart: install ## Install + restart a running luxd-pty first, then the Hub, Display and a running lux-files (terminals keep their programs)
	@uv run --locked --extra display python scripts/restart_terminal.py
	@lux hub restart || { echo "error: 'lux hub restart' failed — see output above. luxd-pty was already restarted, so run 'lux hub restart && lux display restart'" >&2; exit 1; }
	@lux display restart || { echo "error: 'lux display restart' failed — see output above. luxd-pty and the Hub were already restarted, so run 'lux display restart'" >&2; exit 1; }
	@lux-files restart || { echo "error: 'lux-files restart' failed — see output above. The other services were already restarted, so run 'lux-files restart'" >&2; exit 1; }

reload: install ## Install + restart luxd and a running lux-files (display keeps running)
	@lux hub restart || { echo "error: 'lux hub restart' failed — see output above" >&2; exit 1; }
	@echo "luxd restarted through the service supervisor"
	@lux-files restart || { echo "error: 'lux-files restart' failed — see output above. luxd was already restarted, so run 'lux-files restart'" >&2; exit 1; }

prove-reaping: ## Manual regression demo for dead-connection reaping (lux-d84d) — needs a running luxd on branch code (`lux hub restart`); takes ~2 minutes
	@echo "prove-reaping: requires luxd already running the branch's code — run 'lux hub restart' first if unsure"
	@uv run --extra display python scripts/prove_reaping.py & \
	victim=$$!; \
	echo "victim pid=$$victim -- waiting 105s (90s cli-kind lease + 15s poll cycle) for the reap sweep"; \
	sleep 105; \
	echo; \
	echo "--- lux session ls --json (victim connection should be gone) ---"; \
	lux session ls --json; \
	echo; \
	echo "--- lux scene ls --json (reap-proof-victim scene should show owners: []) ---"; \
	lux scene ls --json; \
	echo; \
	kill "$$victim" 2>/dev/null || true; \
	echo "prove-reaping: victim process cleaned up"

clean: ## Remove build artifacts
	rm -rf dist/ .tmp/

DEPOT := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))../.depot

depot: build ## Build and copy wheel to local depot
	@mkdir -p $(DEPOT)
	@cp dist/*.whl $(DEPOT)/
	@echo "depot: $$(ls dist/*.whl | xargs -n1 basename) -> $(DEPOT)/"

metrics: ## Run ABC complexity metrics on src/
	uv run --extra display python tools/run_metrics.py

coverage: ## Run tests with coverage report
	uv run --extra display python tools/run_coverage.py

# Respect explicit overrides, then prefer an executable local install over PATH.
PROBCLI ?= $(shell candidate="$$HOME/Applications/ProB/probcli"; \
    if test -f "$$candidate" && test -x "$$candidate"; then printf '%s' "$$candidate"; \
    else command -v probcli 2>/dev/null; fi)
require_probcli = $(if $(strip $(PROBCLI)),,$(error Install ProB and add probcli to PATH or set PROBCLI=/path/to/probcli))
PROB_SETSIZE ?= 2
PROB_MAXINT ?= 4
PROB_TIMEOUT ?= 60000
PROB_FLAGS = -p DEFAULT_SETSIZE $(PROB_SETSIZE) -p MAXINT $(PROB_MAXINT) -p TIME_OUT $(PROB_TIMEOUT)
Z_SPECS = $(wildcard docs/specs/*.tex)

.PHONY: print-probcli
print-probcli: ## Print the resolved ProB CLI path (diagnostics)
	@printf '%s\n' "$(PROBCLI)"

fuzz: ## Type-check a Z spec with fuzz (usage: make fuzz SPEC=docs/specs/foo.tex)
	@fuzz -t "$(SPEC)" > /dev/null
	@echo "fuzz: $(SPEC) OK"

prob: ## Animate and model-check a Z spec with ProB (usage: make prob SPEC=docs/specs/foo.tex)
	$(require_probcli)
	@echo "--- init ---"
	@"$(PROBCLI)" "$(SPEC)" -init $(PROB_FLAGS) 2>&1 | grep -v "^Promoting\|^Z op\|^% given\|fuzz AST\|^Writing"
	@echo "--- animate ---"
	@"$(PROBCLI)" "$(SPEC)" -animate 20 $(PROB_FLAGS) 2>&1 | grep -E "COVERED|not_covered|Runtime"
	@echo "--- cbc assertions ---"
	@"$(PROBCLI)" "$(SPEC)" -cbc_assertions $(PROB_FLAGS) 2>&1 | grep -E "counter|ASSERTION"
	@echo "--- model check ---"
	@"$(PROBCLI)" "$(SPEC)" -model_check $(PROB_FLAGS) \
		-p MAX_INITIALISATIONS 100 -p MAX_OPERATIONS 5000 2>&1 | \
		grep -E "states|COUNTER|No counter|COVERED|all open|not all"
	@echo "prob: $(SPEC) OK"

# LaTeX intermediate files to remove after compilation
LATEX_ARTIFACTS = *.aux *.log *.out *.bbl *.bcf *.blg *.run.xml *.fls \
                  *.fdb_latexmk *.synctex.gz *.toc \
                  docs/*.aux docs/*.log docs/*.out docs/*.bbl docs/*.bcf docs/*.blg \
                  docs/*.run.xml docs/*.fls docs/*.fdb_latexmk docs/*.synctex.gz \
                  docs/*.toc docs/*.fuzz docs/*.mf docs/fuzz.sty \
                  docs/specs/*.aux docs/specs/*.log docs/specs/*.out \
                  docs/specs/*.fls docs/specs/*.fdb_latexmk docs/specs/*.synctex.gz \
                  docs/specs/*.toc docs/specs/*.fuzz docs/specs/*.mf docs/specs/fuzz.sty \
                  docs/architecture/*.aux docs/architecture/*.log \
                  docs/architecture/*.out docs/architecture/*.toc \
                  docs/architecture/*.fls docs/architecture/*.fdb_latexmk \
                  docs/architecture/*.synctex.gz

TEX_FILES = prfaq.tex docs/architecture/system.tex

prfaq: ## Compile .tex files to .pdf and clean intermediate artifacts
	@for f in $(TEX_FILES); do \
	  echo "Compiling $$f ..."; \
	  dir=$$(dirname "$$f"); base=$$(basename "$$f" .tex); \
	  pdflatex -interaction=nonstopmode -output-directory="$$dir" "$$f" > /dev/null 2>&1; \
	  if [ -f "$$dir/$$base.bib" ] && command -v biber > /dev/null 2>&1; then \
	    (cd "$$dir" && biber "$$base") > /dev/null 2>&1 || true; \
	    pdflatex -interaction=nonstopmode -output-directory="$$dir" "$$f" > /dev/null 2>&1; \
	  fi; \
	  pdflatex -interaction=nonstopmode -output-directory="$$dir" "$$f" > /dev/null 2>&1; \
	  if [ -f "$$dir/$$base.pdf" ]; then \
	    echo "  $$dir/$$base.pdf"; \
	  else \
	    echo "Error: $$f failed to compile" >&2; exit 1; \
	  fi; \
	done
	@rm -f $(LATEX_ARTIFACTS)

font-test: ## Visual font coverage test (SMP + BMP double-struck letters)
	uv run python tools/font-test.py

clean-tex: ## Remove LaTeX intermediate files
	@rm -f $(LATEX_ARTIFACTS)
