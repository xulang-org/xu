# Functional, platform, XACP, package, and smoke test targets.

check test: verify-gen3

# The smoke also runs xacp_cross_protocol_probe against token/no-token TCP peers.
xacp-test: xu-xacp
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/xacp_write_timeout_smoke.py
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/fd_wait_read_smoke.py
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/xacp_proc_output_smoke.py
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/xacp_screenshot_smoke.py
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/xacp_ui_record_smoke.py
	PYTHONPATH="$(abspath $(CURDIR)/scripts)" XU="$(abspath $(XU))" $(PYTHON) scripts/tests/xacp_smoke.py

# Local peers need no external databases or credentials. Product rebuilds are
# explicit (make xu); this target never silently swaps in the Rust oracle.
packages-test:
	XU="$(abspath $(XU))" $(PYTHON) tests/test_sql_driver_boundary.py -v
	XU="$(abspath $(XU))" $(PYTHON) scripts/run_companion.py packages tests/test_packages_regressions.py -v

# Local ARM64 hosted ABI/FFI/event acceptance; device execution is a separate gate.
.PHONY: phone-game-test
phone-game-test: xu-phone xu-native
	$(PYTHON) tests/test_phone_game.py -v
	$(PYTHON) tests/test_phone_apps.py -v

wasm-smoke: $(XU)
	XU="$(abspath $(XU))" ./scripts/tests/wasm32_smoke.sh

wasm-ui-smoke: $(XU)
	sh scripts/tests/wasm_ui_smoke.sh

v018-test: xu
	$(PYTHON) scripts/test_v018_features.py --xu $(CURDIR)/bin/xu

fixtures: fixtures-gen3

# Confirmed bin/xu behavior verification: run everything on the product
# binary itself, not on the gen1 intermediate. Depends on `xu` so the
# chain is rebuilt whenever compiler sources change.
fixtures-gen3: xu
	./scripts/run_fixtures.sh --xu=$(CURDIR)/bin/xu --sub=build --label=gen3

programs-gen3: xu
	./scripts/programs_cross_check.sh --xu=$(CURDIR)/bin/xu

doc-test: xu-doc
	./scripts/tools/doc_test.sh

verify-gen3: fixtures-gen3 programs-gen3 doc-test
	@echo "verify-gen3: PASS"

platform gen1-platform: xu
	./scripts/platform_test.sh --xu=$(CURDIR)/bin/xu --lane=product

cli-platform: xu
	./scripts/cli_platform_test.sh

verify-product-math-x64: xu
	./scripts/product_math_x64_test.sh

verify-product-algorithm-x64: xu
	./scripts/product_algorithm_x64_test.sh
