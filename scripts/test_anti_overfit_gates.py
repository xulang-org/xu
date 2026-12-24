#!/usr/bin/env python3
"""Unit tests for Xu's anti-overfitting / anti-narrowing static contracts and gates."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_pass_stats  # noqa: E402
import audit_perturb_cliffs  # noqa: E402
import check_anti_overfit_contracts as contracts  # noqa: E402


def _make_synthetic_repo(td: Path, ps_count: int = 2, max_passes: int = 2,
                         names: list[str] | None = None,
                         pipeline_src: str | None = None,
                         opt_extra_src: str | None = None,
                         baseline_override: dict | None = None) -> tuple[Path, Path]:
    (td / "src/xu/opt").mkdir(parents=True, exist_ok=True)
    (td / "src/xu/codegen").mkdir(parents=True, exist_ok=True)
    (td / "src/xu/driver").mkdir(parents=True, exist_ok=True)
    (td / "scripts").mkdir(parents=True, exist_ok=True)

    pass_names = names if names is not None else ["alpha", "beta"]
    consts = "\n".join(f"pub const PS_{nm.upper()} = {i}" for i, nm in enumerate(pass_names))
    pushes = "\n".join(f'    names.push("{nm}")' for nm in pass_names)
    (td / "src/xu/opt/pm_timings.xu").write_text(
        f"{consts}\npub const PS_COUNT = {ps_count}\n\n"
        f"fn pm_ps_new(enabled bool) PmPassStats {{\n{pushes}\n}}\n",
        encoding="utf-8",
    )
    (td / "src/xu/opt/pipeline.xu").write_text(
        pipeline_src if pipeline_src is not None else (
            "fn run(pm $&PassManager, f $&mir.Fn) {\n"
            "    _ := pm_ps_b($&pm.stats, PS_ALPHA, opt_alpha(f))\n"
            "}\n"
        ),
        encoding="utf-8",
    )
    (td / "src/xu/opt/pm_par_post.xu").write_text(
        "fn post(ps $&PmPassStats, f $&mir.Fn) {\n"
        "    _ := pm_ps_b(ps, PS_BETA, opt_beta(f))\n"
        "}\n",
        encoding="utf-8",
    )
    (td / "src/xu/driver/driver.xu").write_text("fn drv() {}\n", encoding="utf-8")
    if opt_extra_src is not None:
        (td / "src/xu/opt/extra.xu").write_text(opt_extra_src, encoding="utf-8")

    baseline = {
        "schema_version": 1,
        "snapshot_version": "0.20.20",
        "max_opt_passes": max_passes,
        "xu_fast_zero_hit_allowlist": [],
        "xu_zero_hit_allowlist": [],
        "bench_only_allowlist": [],
        "overfit_skew_allowlist": [],
        "dead_everywhere_allowlist": [],
        "known_cliffs": [],
    }
    if baseline_override:
        baseline.update(baseline_override)
    bpath = td / "scripts/anti_overfit_baseline.json"
    bpath.write_text(json.dumps(baseline, indent=2), encoding="utf-8")
    return td, bpath


class AntiOverfitContractTests(unittest.TestCase):
    def test_synthetic_clean_repo_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, bpath = _make_synthetic_repo(Path(tmp))
            self.assertEqual(contracts.check_repo(root, bpath), [])

    def test_c1_mismatched_ps_count_and_ceiling_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, bpath = _make_synthetic_repo(Path(tmp), ps_count=3, max_passes=2)
            errs = contracts.check_repo(root, bpath)
            self.assertTrue(any("C1" in e for e in errs), errs)

    def test_c2_uninstrumented_opt_call_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, bpath = _make_synthetic_repo(
                Path(tmp),
                pipeline_src=(
                    "fn run(pm $&PassManager, f $&mir.Fn) {\n"
                    "    _ := opt_secret_hack(f)\n"
                    "}\n"
                ),
            )
            errs = contracts.check_repo(root, bpath)
            self.assertTrue(any("opt_secret_hack" in e for e in errs), errs)

    def test_c3_stale_allowlist_and_nonempty_skew_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, bpath = _make_synthetic_repo(
                Path(tmp),
                baseline_override={
                    "bench_only_allowlist": ["deleted_pass"],
                    "overfit_skew_allowlist": ["alpha"],
                },
            )
            errs = contracts.check_repo(root, bpath)
            self.assertTrue(any("deleted_pass" in e for e in errs), errs)
            self.assertTrue(any("overfit_skew_allowlist" in e for e in errs), errs)

    def test_c4_hardcoded_bench_name_in_code_fails_comment_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, bpath = _make_synthetic_repo(
                Path(tmp),
                opt_extra_src='// note about blackscholes is fine in comments\nfn f() bool { << name == "blackscholes" }\n',
            )
            errs = contracts.check_repo(root, bpath)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("C4", errs[0])

    def test_real_repo_contracts_if_baseline_present(self) -> None:
        bpath = ROOT / "scripts/anti_overfit_baseline.json"
        if not bpath.is_file():
            self.skipTest("baseline not yet generated")
        self.assertEqual(contracts.check_repo(ROOT, bpath), [])


class PassStatsGateTests(unittest.TestCase):
    def test_xu_fast_new_zero_hit_fails_and_ratchet_tightens(self) -> None:
        baseline = {
            "xu_fast_zero_hit_allowlist": ["old_zero"],
            "xu_zero_hit_allowlist": [],
            "bench_only_allowlist": [],
            "overfit_skew_allowlist": [],
            "dead_everywhere_allowlist": [],
        }
        rows = [
            {"pass": "old_zero", "category": "dead_everywhere", "dogfood_hits": 0},
            {"pass": "new_zero", "category": "dead_everywhere", "dogfood_hits": 0},
        ]
        fails, tips = audit_pass_stats.evaluate_gate(rows, {"xu_fast"}, {}, baseline)
        self.assertTrue(any("new_zero" in f for f in fails), fails)
        self.assertEqual(tips, [])

        rows_improved = [
            {"pass": "old_zero", "category": "core_universal", "dogfood_hits": 5},
        ]
        fails_ok, tips_ok = audit_pass_stats.evaluate_gate(rows_improved, {"xu_fast"}, {}, baseline)
        self.assertEqual(fails_ok, [])
        self.assertTrue(any("old_zero" in t for t in tips_ok), tips_ok)

        fails_strict, _ = audit_pass_stats.evaluate_gate(
            rows_improved, {"xu_fast"}, {}, baseline, strict_ratchet=True
        )
        self.assertTrue(any("old_zero" in f for f in fails_strict), fails_strict)

    def test_full_mode_rejects_new_bench_only_skew_dead_and_skip(self) -> None:
        baseline = {
            "xu_fast_zero_hit_allowlist": [],
            "xu_zero_hit_allowlist": [],
            "bench_only_allowlist": ["known_bo"],
            "overfit_skew_allowlist": [],
            "dead_everywhere_allowlist": [],
        }
        rows = [
            {"pass": "known_bo", "category": "bench_only_suspect", "dogfood_hits": 0},
            {"pass": "sneaky_bo", "category": "bench_only_suspect", "dogfood_hits": 0},
            {"pass": "skewed", "category": "overfit_skew", "dogfood_hits": 1},
            {"pass": "dead_one", "category": "dead_everywhere", "dogfood_hits": 0},
        ]
        fails, _ = audit_pass_stats.evaluate_gate(
            rows, {"xu", "bench_arm64"}, {"xu": 1}, baseline
        )
        joined = "\n".join(fails)
        for needle in ("compile failure/skip", "sneaky_bo", "skewed", "dead_one"):
            self.assertIn(needle, joined)
        self.assertNotIn("known_bo", joined)


class PerturbCliffGateTests(unittest.TestCase):
    def test_cliff_gate_rejects_cliff_equiv_and_empty(self) -> None:
        baseline = {"known_cliffs": []}
        self.assertTrue(audit_perturb_cliffs.evaluate_cliff_gate([], [], baseline))
        self.assertTrue(
            audit_perturb_cliffs.evaluate_cliff_gate(
                [{"bench": "a", "variant": "helper_fn", "target": "macos-arm64", "orig_s": 0.01, "var_s": 0.01, "delta_pct": 0.0, "flag": "OK", "dropped": []}],
                ["a/struct_wrap/macos-arm64:ok=True,eq=False"],
                baseline,
            )
        )
        fails = audit_perturb_cliffs.evaluate_cliff_gate(
            [{"bench": "a", "variant": "struct_wrap", "target": "macos-arm64", "orig_s": 0.02, "var_s": 0.04, "delta_pct": 100.0, "flag": "CLIFF", "dropped": ["loop_bce:2->0"]}],
            [],
            baseline,
        )
        self.assertTrue(any("confirmed CLIFF a/struct_wrap/macos-arm64" in f for f in fails), fails)

    def test_cliff_gate_accepts_ok_and_pass_drop_without_cliff(self) -> None:
        rows = [
            {"bench": "a", "variant": "runtime_bound", "target": "macos-arm64", "orig_s": 0.01, "var_s": 0.011, "delta_pct": 10.0, "flag": "PASS_DROP", "dropped": ["ra_split:2->1"]},
            {"bench": "b", "variant": "helper_fn", "target": "macos-arm64", "orig_s": 0.02, "var_s": 0.02, "delta_pct": 0.0, "flag": "OK", "dropped": []},
        ]
        self.assertEqual(audit_perturb_cliffs.evaluate_cliff_gate(rows, [], {"known_cliffs": []}), [])

    def test_helper_fn_and_scoped_struct_wrap_generated(self) -> None:
        src = audit_perturb_cliffs.builtin_corpus()[0][1]
        variants = dict((v[0], v[2]) for v in audit_perturb_cliffs.auto_perturb_source("slice_sum", src))
        self.assertIn("runtime_bound", variants)
        self.assertIn("helper_fn", variants)
        self.assertIn("fn pert_step_fn(", variants["helper_fn"])


if __name__ == "__main__":
    unittest.main()
