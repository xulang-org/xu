# Architecture, boundary, safety, equivalence, and CI gate targets.

ncall:
	$(PYTHON) scripts/check_ncall_registry.py

global-slots:
	$(PYTHON) scripts/check_global_slots.py

stdlib-matrix:
	$(PYTHON) scripts/generate_stdlib_matrix.py

stdlib-matrix-check:
	$(PYTHON) scripts/generate_stdlib_matrix.py --check

safety: xu
	./scripts/safety_test.sh --xu=$(CURDIR)/bin/xu

# Product-lane multi-instance memory-safety batteries.
# Override compiler: make memsafe XU=/path/to/xu
XU_PRODUCT ?= /tmp/xu_prod
.PHONY: memsafe memsafe-gate
memsafe:
	XU="$(XU_PRODUCT)" python3 scripts/memsafe_multi_test.py --xu "$(XU_PRODUCT)"
	XU="$(XU_PRODUCT)" python3 scripts/tests/memsafe_drop_multi_test.py
	XU="$(XU_PRODUCT)" python3 scripts/tests/memsafe_field_assign_ledger_test.py
	XU="$(XU_PRODUCT)" python3 scripts/tests/memsafe_string_hold_test.py
	XU="$(XU_PRODUCT)" python3 scripts/tests/memsafe_foreach_ledger_test.py
	XU="$(XU_PRODUCT)" python3 scripts/tests/memsafe_heap_ledger_test.py

memsafe-gate: xu
	$(PYTHON) scripts/test_memory_safety.py --xu $(CURDIR)/bin/xu

diff-fuzz: xu
	$(PYTHON) scripts/test_compiler_diff_fuzz.py --compiler $(CURDIR)/bin/xu --count 40 --crash-count 40

debug-backtrace: xu
	$(PYTHON) scripts/test_debug_and_backtrace.py --compiler $(CURDIR)/bin/xu

coro-stack: xu
	$(PYTHON) scripts/test_coro_elastic_stack.py --compiler $(CURDIR)/bin/xu

subcommands-test: xu
	$(PYTHON) scripts/test_all_subcommands.py --compiler $(CURDIR)/bin/xu

safety-cross: xu
	./scripts/safety_cross_target.sh

safety-embedded: xu
	./scripts/safety_embedded.sh

safety-escape: xu
	./scripts/safety_escape_test.sh

hardening-gate: xu
	./scripts/hardening_gate.sh $(HARDENING_GATE_ARGS)

boundary:
	$(PYTHON) scripts/check_bootstrap_xu_boundary.py --strict-freeze

compiler-layers:
	$(PYTHON) scripts/check_compiler_layers.py

anti-overfit-contracts:
	$(PYTHON) scripts/check_anti_overfit_contracts.py
	$(PYTHON) scripts/test_anti_overfit_gates.py

check-anti-overfit: anti-overfit-contracts
	$(PYTHON) scripts/audit_pass_stats.py --xu $(CURDIR)/bin/xu --stdlib $(CURDIR)/src --groups xu_fast --jobs 2 --gate
	$(PYTHON) scripts/audit_perturb_cliffs.py --xu $(CURDIR)/bin/xu --stdlib $(CURDIR)/src --corpus builtin --runs 3 --gate

check-perturb-cliffs:
	$(PYTHON) scripts/audit_perturb_cliffs.py --xu $(CURDIR)/bin/xu --stdlib $(CURDIR)/src --corpus auto --runs 5 --gate

audit-anti-overfit: anti-overfit-contracts
	$(PYTHON) scripts/audit_pass_stats.py --xu $(CURDIR)/bin/xu --stdlib $(CURDIR)/src --groups xu,nexus,xuos,bench_arm64,bench_x64 --jobs 4 --gate
	$(PYTHON) scripts/audit_perturb_cliffs.py --xu $(CURDIR)/bin/xu --stdlib $(CURDIR)/src --corpus auto --runs 5 --gate

equiv-oracle:
	$(PYTHON) scripts/tools/equiv_oracle.py --base $(BIN)/xu.base --candidate $(XU)

bench-compiler:
	$(PYTHON) scripts/bench/bench_compiler.py --base $(BIN)/xu.base --candidate $(XU)

# Run the executable policy gate on every CI bundle, even when
# bin/xu is already up to date and the self-host recipe is not re-evaluated.
ci-fast: boundary compiler-layers anti-overfit-contracts ncall global-slots fixtures
ci: ci-fast safety memsafe-gate v018-test safety-cross safety-embedded debug-backtrace coro-stack subcommands-test diff-fuzz verify-gen3
