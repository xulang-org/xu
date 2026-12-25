# Xu — hosted compiler is the product. Self-host: previous bin/xu (or
# developer/bin snapshot) compiles gen1 → gen2 → gen3, then gen4 only if needed;
# cmp gen2 gen3 confirms Gen3; a transition requires cmp gen3 gen4.

# Publishing with BUMP updates versions as a prerequisite, never while parsing
# the Makefile (so make -n and make help cannot accidentally bump a version).
PYTHON     ?= python3
export XU_ROOT := $(CURDIR)
BIN        := bin
EXE_SUFFIX := $(if $(filter Windows_NT,$(OS)),.exe,)
XU         := $(BIN)/xu$(EXE_SUFFIX)

.DEFAULT_GOAL := help

.PHONY: help memsafe all xu xu-desktop xu-phone xu-fmt xu-doctor xu-map xu-doc xu-setup xu-update xu-lsp xu-native xu-xacp xu-platform tools \
	server-build-local server-build-linux server-check-linux server-start server-health server-smoke-local server-unit \
	server-remote-check server-remote-deploy server-remote-status server-remote-health server-remote-smoke \
	server-remote-restart server-remote-stop server-remote-rollback \
	check test selfhost product-selfhost wasm-smoke wasm-ui-smoke \
	ncall fixtures fixtures-gen3 programs-gen3 verify-gen3 \
	safety safety-cross safety-embedded safety-escape hardening-gate diff-fuzz debug-backtrace coro-stack subcommands-test \
	platform gen1-platform cli-platform bench bench-runtime bench-stdlib bench-opt-levels bench-nbody-residency bench-opt-full bench-crosslang bench-language eval bench-game \
	stdlib-matrix stdlib-matrix-check \
	verify-product-math-x64 verify-product-algorithm-x64 \
	ci ci-fast doc-test packages-test xacp-test v018-test \
	boundary compiler-layers anti-overfit-contracts check-anti-overfit check-perturb-cliffs audit-anti-overfit equiv-oracle bench-compiler module-path-check release-version-prepare release-version-sync release-version-check \
	clean

help:
	@echo "Xu — hosted compiler"
	@echo
	@echo "Product"
	@echo "  make all / xu        hosted compiler → $(XU) then $(BIN)/platform/<os>-<arch>/xu (seed: bin/xu or developer/bin)"
	@echo "  make xu BUMP=patch   bump VERSION + all manifest xu: fields, then rebuild (also minor/major)"
	@echo "  make release-version-sync / release-version-check  align/check manifests against VERSION"
	@echo "  make xu-platform     cross product xu → $(BIN)/platform/<os>-<arch>/ (needs $(XU); XU_SKIP_CROSS=1 / XU_PLATFORM_TARGETS=…)"
	@echo "  product compiler consumers use scripts/run_product_compiler.sh (XUPATH/cache isolated)"
	@echo "  make xu-desktop / xu-phone / xu-doctor / xu-fmt / xu-map / xu-doc / xu-update / xu-setup / xu-lsp / xu-native / xu-xacp"
	@echo "  make tools           build all 11 product tools (needs $(XU))"
	@echo "  make server-*        local/remote Xu HTTP server build, check, deploy & rollback (see mk/release.mk)"
	@echo "  make product-selfhost / selfhost   hosted Gen1→Gen2→Gen3 fixed-point chain"
	@echo
	@echo "Verification & Gates (see mk/test.mk, mk/gates.mk)"
	@echo "  make verify-gen3     fixtures-gen3 + programs-gen3 + doc-test on confirmed $(XU)"
	@echo "  make boundary / compiler-layers / anti-overfit-contracts / check-anti-overfit / audit-anti-overfit / equiv-oracle / bench-compiler / ncall / hardening-gate"
	@echo "  make safety / memsafe / memsafe-gate / safety-cross / safety-embedded / safety-escape"
	@echo "  make platform / cli-platform / wasm-smoke / wasm-ui-smoke / xacp-test / packages-test / v018-test"
	@echo "  make ci-fast / ci    aggregate policy and regression gates"
	@echo
	@echo "Benchmarks (see mk/bench.mk)"
	@echo "  make bench / bench-runtime / bench-stdlib / bench-opt-levels / bench-opt-full / bench-crosslang / bench-language / bench-game"
	@echo "  make clean"

all: xu

COMPILE_XU   := $(wildcard src/cmd/compile/*.xu)
XU_PKG_XU    := $(wildcard src/xu/*/*.xu)
XU_SOURCE_XU := $(shell find -P src -type f -name '*.xu' -print 2>/dev/null | LC_ALL=C sort)
SELFHOST_POLICY := scripts/gen1_sources.sh scripts/xu_host_seed.sh scripts/build_hosted_chain.sh \
	scripts/seed_phase_c_bridge.py \
	scripts/check_module_paths.py \
	scripts/install_product_executable.sh \
	BOUNDARY.json scripts/check_bootstrap_xu_boundary.py scripts/run_product_compiler.sh \
	scripts/build_platform_xu.sh scripts/build_product_tools.sh scripts/cli_platform_test.sh \
	scripts/pack_developer_xu.sh scripts/deploy_xu_server.sh scripts/deploy_xu_remote.sh scripts/pack_macos_ui_app.py \
	scripts/pack_macos_ui_oneexe.py scripts/pack_linux_ui_oneexe.py scripts/pack_windows_ui_oneexe.py \
	scripts/companion_repos.py scripts/run_companion.py

# Self-host: previous hosted xu (or developer/bin snapshot) compiles the
# next Gen1. Primer is not on this path.
$(XU): VERSION src/cmd/compile/xu.xun scripts/module_versions.py $(COMPILE_XU) $(XU_PKG_XU) $(XU_SOURCE_XU) $(SELFHOST_POLICY) | $(BIN)
	@set -e; $(PYTHON) scripts/check_bootstrap_xu_boundary.py --strict-freeze; \
	seed="$$(./scripts/xu_host_seed.sh)"; \
	./scripts/build_hosted_chain.sh "$$seed" "$(XU)"

include mk/build.mk
include mk/gates.mk
include mk/test.mk
include mk/bench.mk
include mk/release.mk
