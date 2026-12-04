# Benchmark & language evaluation targets.

bench:
	$(PYTHON) scripts/run_companion.py bench scripts/bench_compile.sh

bench-runtime: xu
	$(PYTHON) scripts/run_companion.py bench scripts/bench_runtime.sh

bench-stdlib: xu
	$(PYTHON) scripts/run_companion.py bench scripts/bench_stdlib.sh

bench-opt-levels:
	$(PYTHON) scripts/run_companion.py bench scripts/bench_opt_levels.sh --check

bench-nbody-residency:
	$(PYTHON) scripts/run_companion.py bench scripts/test_nbody_residency.sh --xu="$(abspath $(XU))"

bench-opt-full:
	$(PYTHON) scripts/run_companion.py bench scripts/bench_opt_full.sh

bench-crosslang: xu
	$(PYTHON) scripts/run_companion.py bench scripts/bench_crosslang.py --out /tmp/xu_cross.txt

# Uses existing bin/xu; does not rebuild the compiler.
bench-language:
	$(PYTHON) scripts/language_eval.py

# Alias: same global evaluation.
eval: bench-language

bench-game: xu
	$(PYTHON) scripts/run_companion.py bench scripts/bench_game.py --out reports/game.txt --report reports/game.md
