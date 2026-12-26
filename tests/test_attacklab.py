"""Unit tests for Yuma AttackLab."""

from __future__ import annotations

import json
import re
import unittest

from yuma_attacklab.epochs import run_epoch_scenario, run_epoch_suite
from yuma_attacklab.report import render_html_report
from yuma_attacklab.sim import (
    DEFAULT_KAPPA,
    DEFAULT_SEED,
    MECHANISMS,
    SCENARIOS,
    build_scenario,
    run_simulation,
    yuma_kappa_clip,
)


class TestYumaAttackLab(unittest.TestCase):
    """Core correctness, invariance, and determinism tests."""

    def test_clipping_never_increases_any_weight(self) -> None:
        """yuma_kappa_clip clipped weights must be element-wise <= original weights."""
        for scenario_name in SCENARIOS:
            instance = build_scenario(scenario_name, seed=DEFAULT_SEED)
            out = yuma_kappa_clip(instance.stakes, instance.weights, kappa=DEFAULT_KAPPA)
            for i, (orig_row, clip_row) in enumerate(
                zip(instance.weights, out.clipped_weights)
            ):
                for j, (w_orig, w_clip) in enumerate(zip(orig_row, clip_row)):
                    self.assertLessEqual(
                        w_clip,
                        w_orig + 1e-15,
                        f"Weight increased at scenario={scenario_name}, v={i}, m={j}",
                    )

    def test_rewards_sum_to_one_every_scenario_and_mechanism(self) -> None:
        """Normalized miner rewards must sum to 1 within 1e-9 for all scenario x mechanism pairs."""
        results = run_simulation(scenario="all", seed=DEFAULT_SEED, kappa=DEFAULT_KAPPA)
        self.assertEqual(set(results["scenarios"].keys()), set(SCENARIOS))
        for scen_name, scen_data in results["scenarios"].items():
            self.assertEqual(set(scen_data["mechanisms"].keys()), set(MECHANISMS))
            for mech_name, metrics in scen_data["mechanisms"].items():
                total = sum(metrics["rewards"])
                self.assertAlmostEqual(
                    total,
                    1.0,
                    delta=1e-9,
                    msg=f"Rewards sum != 1 for {scen_name} x {mech_name}: {total}",
                )
                att_share = metrics["attacker_reward_share"]
                share_sum = metrics["honest_reward_share"] + (
                    att_share if att_share is not None else 0.0
                )
                self.assertAlmostEqual(
                    share_sum,
                    1.0,
                    delta=1e-9,
                    msg=f"Share sum != 1 for {scen_name} x {mech_name}: {share_sum}",
                )

    def test_honest_baseline_spearman_high_for_yuma(self) -> None:
        """Honest baseline Spearman correlation must be > 0.8 for yuma_kappa_clip."""
        results = run_simulation(
            scenario="honest_baseline", seed=DEFAULT_SEED, kappa=DEFAULT_KAPPA
        )
        spearman = results["scenarios"]["honest_baseline"]["mechanisms"][
            "yuma_kappa_clip"
        ]["spearman_rank_correlation"]
        self.assertGreater(spearman, 0.8)

    def test_collusion_hurts_naive_more_than_yuma(self) -> None:
        """Collusion must raise attacker reward share more under naive mean than yuma_kappa_clip."""
        results = run_simulation(
            scenario="collusion_ring", seed=DEFAULT_SEED, kappa=DEFAULT_KAPPA
        )
        mechs = results["scenarios"]["collusion_ring"]["mechanisms"]
        naive_att = mechs["naive_stake_weighted_mean"]["attacker_reward_share"]
        yuma_att = mechs["yuma_kappa_clip"]["attacker_reward_share"]
        self.assertGreater(naive_att, yuma_att)

    def test_determinism_same_seed_identical_results(self) -> None:
        """Running with the same seed twice must produce identical results dicts and JSON."""
        r1 = run_simulation(scenario="all", seed=12345, kappa=0.5)
        r2 = run_simulation(scenario="all", seed=12345, kappa=0.5)
        self.assertEqual(r1, r2)
        self.assertEqual(json.dumps(r1, sort_keys=True), json.dumps(r2, sort_keys=True))

    def test_lazy_free_riders_earn_near_nothing(self) -> None:
        """Lazy free-riders with near-zero quality should earn < 5% total under yuma_kappa_clip."""
        results = run_simulation(
            scenario="lazy_free_rider", seed=DEFAULT_SEED, kappa=DEFAULT_KAPPA
        )
        yuma_att = results["scenarios"]["lazy_free_rider"]["mechanisms"][
            "yuma_kappa_clip"
        ]["attacker_reward_share"]
        self.assertLess(yuma_att, 0.05)

    def test_html_report_self_contained_no_external_urls(self) -> None:
        """Generated HTML report must contain inline SVG and zero http(s):// references."""
        results = run_simulation(scenario="all", seed=DEFAULT_SEED, kappa=DEFAULT_KAPPA)
        html_doc = render_html_report(results)
        self.assertIn("<svg", html_doc)
        self.assertIn("collusion_ring", html_doc)
        self.assertIsNone(
            re.search(r"https?://", html_doc),
            "HTML report must not contain external http:// or https:// references",
        )



class TestV2FindingsLocked(unittest.TestCase):
    """Known-answer tests locking the v1 QC findings (cliff, whale, formulas)."""

    def test_known_answer_kappa_consensus_majority(self) -> None:
        # Stakes 0.6/0.4, kappa 0.5: miner 0 consensus is validator A's 1.0
        # (0.6 >= kappa), miner 1 consensus is 0.0 (only 0.4 stake supports 1.0).
        from yuma_attacklab.sim import yuma_kappa_clip as clip

        out = clip([0.6, 0.4], [[1.0, 0.0], [0.0, 1.0]], kappa=0.5)
        self.assertEqual(out.consensus, [1.0, 0.0])
        self.assertEqual(out.clipped_weights, [[1.0, 0.0], [0.0, 0.0]])
        self.assertEqual(out.rewards, [1.0, 0.0])

    def test_exactly_kappa_counts_as_consensus(self) -> None:
        # Stakes exactly kappa each: both miners reach consensus 1.0, no clipping.
        from yuma_attacklab.sim import yuma_kappa_clip as clip

        out = clip([0.5, 0.5], [[1.0, 0.0], [0.0, 1.0]], kappa=0.5)
        self.assertEqual(out.consensus, [1.0, 1.0])
        self.assertEqual(out.rewards, [0.5, 0.5])

    def test_whale_above_kappa_captures_everything(self) -> None:
        results = run_simulation(scenario="stake_whale", seed=DEFAULT_SEED, kappa=0.5)
        mechs = results["scenarios"]["stake_whale"]["mechanisms"]
        self.assertEqual(mechs["yuma_kappa_clip"]["honest_reward_share"], 0.0)
        self.assertEqual(mechs["yuma_kappa_clip"]["attacker_reward_share"], 1.0)
        self.assertGreater(
            mechs["naive_stake_weighted_mean"]["honest_reward_share"], 0.4
        )

    def test_kappa_cliff_direction(self) -> None:
        from yuma_attacklab.sim import evaluate_mechanism

        def honest(share: float, mech: str) -> float:
            inst = build_scenario(
                "collusion_ring", seed=DEFAULT_SEED, attacker_stake_share=share
            )
            return evaluate_mechanism(inst, mech, kappa=0.5)["honest_reward_share"]

        self.assertGreater(honest(0.45, "yuma_kappa_clip"), 0.9)
        self.assertLess(honest(0.50, "yuma_kappa_clip"), 0.5)
        self.assertEqual(honest(0.51, "yuma_kappa_clip"), 0.0)
        # Naive leaks roughly linearly: honest share falls as stake grows.
        self.assertGreater(
            honest(0.10, "naive_stake_weighted_mean"),
            honest(0.45, "naive_stake_weighted_mean"),
        )
        self.assertGreater(honest(0.45, "naive_stake_weighted_mean"), 0.5)
        self.assertLess(honest(0.49, "naive_stake_weighted_mean"), 0.5)

    def test_metric_formulas_known_answers(self) -> None:
        from yuma_attacklab.sim import (
            gini_coefficient,
            sigmoid_trust,
            spearman_rank_correlation,
        )

        self.assertAlmostEqual(gini_coefficient([0.25] * 4), 0.0, delta=1e-12)
        self.assertAlmostEqual(gini_coefficient([0.0, 0.0, 0.0, 1.0]), 0.75, delta=1e-12)
        self.assertAlmostEqual(
            spearman_rank_correlation([1.0, 2.0, 3.0], [10.0, 20.0, 30.0]), 1.0, delta=1e-12
        )
        self.assertAlmostEqual(
            spearman_rank_correlation([1.0, 2.0, 3.0], [30.0, 20.0, 10.0]), -1.0, delta=1e-12
        )
        self.assertAlmostEqual(sigmoid_trust(0.5, 0.5), 0.5, delta=1e-12)

    def test_scenario_invariants(self) -> None:
        for name in SCENARIOS:
            inst = build_scenario(name, seed=DEFAULT_SEED)
            self.assertAlmostEqual(sum(inst.stakes), 1.0, delta=1e-9, msg=name)
            for row in inst.weights:
                self.assertAlmostEqual(sum(row), 1.0, delta=1e-9, msg=name)
            for q in inst.miner_qualities:
                self.assertGreaterEqual(q, 0.0, msg=name)
                self.assertLessEqual(q, 1.0, msg=name)

    def test_weight_copying_report_shows_na_and_copier_trust(self) -> None:
        results = run_simulation(scenario="all", seed=DEFAULT_SEED, kappa=0.5)
        html_doc = render_html_report(results)
        self.assertIn("weight_copying", html_doc)
        self.assertIn("n/a", html_doc)
        self.assertIn("kappa-majority capture", html_doc)
        copy_mech = results["scenarios"]["weight_copying"]["mechanisms"]["yuma_kappa_clip"]
        self.assertGreater(
            copy_mech["validator_trust"]["attacker_mean"],
            copy_mech["validator_trust"]["honest_mean"],
        )

    def test_dashboard_data_matches_direct_simulation(self) -> None:
        from yuma_attacklab.dashboard import (
            build_dashboard_data,
            render_dashboard_html,
        )
        from yuma_attacklab.sim import evaluate_mechanism

        data = build_dashboard_data(seed=DEFAULT_SEED)
        # Spot-check 3 embedded points against direct Python computation.
        for scenario, kappa, share in (
            ("collusion_ring", 0.50, 0.35),
            ("stake_whale", 0.50, 0.55),
            ("sybil_swarm", 0.40, 0.30),
        ):
            inst = build_scenario(
                scenario, seed=DEFAULT_SEED, attacker_stake_share=share
            )
            idx = data["stake_grid"].index(share)
            for mech in MECHANISMS:
                direct = evaluate_mechanism(inst, mech, kappa=kappa)[
                    "honest_reward_share"
                ]
                embedded = data["scenarios"][scenario][f"{kappa:.2f}"][mech][idx]
                self.assertAlmostEqual(embedded, round(direct, 4), delta=1e-9)
        html_doc = render_dashboard_html(seed=DEFAULT_SEED)
        self.assertIn('type="range"', html_doc)
        self.assertIn("1-kappa", html_doc)
        self.assertIn("Honest consensus lost", html_doc)
        self.assertIn("kappa cliff", html_doc)
        self.assertIsNone(re.search(r"https?://", html_doc))

    def test_subnet_scale_population(self) -> None:
        # 256 miners / 64 validators: headline directions must survive scale.
        results = run_simulation(
            scenario="all", seed=DEFAULT_SEED, kappa=0.5,
            n_miners=256, n_validators=64,
        )
        self.assertEqual(results["meta"]["num_miners"], 256)
        self.assertEqual(results["meta"]["num_validators"], 64)
        coll = results["scenarios"]["collusion_ring"]["mechanisms"]
        self.assertGreater(
            coll["naive_stake_weighted_mean"]["attacker_reward_share"], 0.30)
        self.assertLess(
            coll["yuma_kappa_clip"]["attacker_reward_share"], 0.10)
        whale = results["scenarios"]["stake_whale"]["mechanisms"]
        self.assertEqual(whale["yuma_kappa_clip"]["honest_reward_share"], 0.0)
        copy_mech = results["scenarios"]["weight_copying"]["mechanisms"][
            "yuma_kappa_clip"]
        self.assertGreater(
            copy_mech["validator_trust"]["attacker_mean"],
            copy_mech["validator_trust"]["honest_mean"],
        )


class TestMultiEpoch(unittest.TestCase):
    """v3: bond-EMA dynamics lock the headline multi-epoch findings."""

    def test_ramp_capture_at_kappa_crossing(self) -> None:
        s = run_epoch_scenario("collusion_ramp", epochs=100, seed=42)
        # Capture lands exactly when attacker stake crosses 1-kappa=0.5,
        # not earlier: bonds do not slow miner-side capture.
        self.assertEqual(s["time_to_capture_epoch"], 81)
        before = s["series"][79]
        at = s["series"][80]
        self.assertGreater(before["honest_reward_share"], 0.8)
        self.assertEqual(at["honest_reward_share"], 0.0)
        # Attacker dividends flip in the same epoch as incentive capture.
        self.assertLess(before["attacker_dividend_share"], 0.1)
        self.assertGreater(at["attacker_dividend_share"], 0.7)

    def test_sudden_vs_ramp_cumulative(self) -> None:
        ramp = run_epoch_scenario("collusion_ramp", epochs=100, seed=42)
        sudden = run_epoch_scenario("collusion_sudden", epochs=100, seed=42)
        self.assertEqual(sudden["time_to_capture_epoch"], 1)
        self.assertLess(
            ramp["cumulative_attacker_reward_share"],
            sudden["cumulative_attacker_reward_share"],
        )
        self.assertAlmostEqual(
            sudden["cumulative_attacker_reward_share"], 1.0, places=6)

    def test_weight_copying_dividends_track_stake(self) -> None:
        s = run_epoch_scenario("weight_copying_epochs", epochs=100, seed=42)
        self.assertIsNone(s["time_to_capture_epoch"])
        # Copiers hold 30% stake and keep ~30% of dividends: bond EMA
        # does not penalize copying in this model.
        self.assertGreater(s["cumulative_attacker_dividend_share"], 0.29)
        self.assertLess(s["cumulative_attacker_dividend_share"], 0.32)
        self.assertGreater(s["final"]["attacker_bond_share"], 0.30)

    def test_whale_exit_miner_recovers_before_dividends(self) -> None:
        s = run_epoch_scenario("whale_capture_exit", epochs=100, seed=42)
        pre = s["series"][24]["honest_dividend_share"]
        exit_epoch = s["series"][75]
        # Miner incentive recovers immediately on exit...
        self.assertGreater(exit_epoch["honest_reward_share"], 0.9)
        # ...but honest dividends lag pre-capture levels (bond rebuild).
        self.assertLess(exit_epoch["honest_dividend_share"], pre - 0.05)
        self.assertAlmostEqual(
            s["series"][99]["honest_dividend_share"], pre, delta=0.02)

    def test_liquid_alpha_speeds_dividend_recovery(self) -> None:
        flat = run_epoch_scenario("whale_capture_exit", epochs=100, seed=42)
        liquid = run_epoch_scenario(
            "whale_capture_exit", epochs=100, seed=42, liquid_alpha=True)
        self.assertGreater(
            liquid["series"][75]["honest_dividend_share"],
            flat["series"][75]["honest_dividend_share"] + 0.05,
        )
        # Miner-side capture timing is identical: alpha only moves bonds.
        self.assertEqual(
            liquid["time_to_capture_epoch"], flat["time_to_capture_epoch"])

    def test_epoch_suite_deterministic_and_shaped(self) -> None:
        a = run_epoch_suite(epochs=20, seed=7)
        b = run_epoch_suite(epochs=20, seed=7)
        self.assertEqual(a["meta"]["version"], "4.0.0")
        self.assertEqual(a["meta"]["bond_alpha"], 0.1)
        for name, s in a["scenarios"].items():
            self.assertEqual(len(s["series"]), 20)
            self.assertEqual(
                s["cumulative_honest_reward_share"],
                b["scenarios"][name]["cumulative_honest_reward_share"],
            )


class TestV4CommitRevealImmunity(unittest.TestCase):
    def test_commit_reveal_taxes_copier_after_shock(self) -> None:
        base = run_epoch_scenario(
            "weight_copying_epochs", seed=42, quality_shock_epoch=50)
        d1 = run_epoch_scenario(
            "weight_copying_epochs", seed=42, quality_shock_epoch=50,
            commit_reveal_delay=1)
        d5 = run_epoch_scenario(
            "weight_copying_epochs", seed=42, quality_shock_epoch=50,
            commit_reveal_delay=5)
        self.assertAlmostEqual(
            base["cumulative_attacker_dividend_share"], 0.3048, places=3)
        self.assertLess(
            d1["cumulative_attacker_dividend_share"],
            base["cumulative_attacker_dividend_share"])
        self.assertLess(
            d5["cumulative_attacker_dividend_share"],
            d1["cumulative_attacker_dividend_share"])

    def test_commit_reveal_does_not_delay_ramp_capture(self) -> None:
        for delay in (0, 1, 5):
            run = run_epoch_scenario(
                "collusion_ramp", seed=42, commit_reveal_delay=delay)
            self.assertEqual(run["time_to_capture_epoch"], 81)

    def test_immunity_pruning_blocks_ramp_but_churns_honest(self) -> None:
        run = run_epoch_scenario(
            "collusion_ramp", seed=42, immunity_epochs=11, prune_interval=5)
        self.assertIsNone(run["time_to_capture_epoch"])
        self.assertGreater(run["cumulative_honest_reward_share"], 0.99)
        self.assertEqual(run["deregistered"]["attacker"], 4)
        self.assertEqual(run["deregistered"]["honest"], 15)

    def test_v4_defaults_preserve_v3_numbers(self) -> None:
        run = run_epoch_scenario("collusion_ramp", seed=42)
        self.assertEqual(run["time_to_capture_epoch"], 81)
        self.assertEqual(run["deregistered"]["honest"], 0)
        self.assertAlmostEqual(
            run["cumulative_attacker_reward_share"], 0.253, places=2)

    def test_dashboard_has_epoch_chart_no_external_urls(self) -> None:
        from yuma_attacklab.dashboard import render_dashboard_html
        html = render_dashboard_html(seed=42)
        self.assertIn("capture epoch 81", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)


if __name__ == "__main__":
    unittest.main()
