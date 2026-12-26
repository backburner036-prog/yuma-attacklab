"""Command-line interface for Yuma AttackLab.

Usage:
    python3 -m yuma_attacklab run --scenario all
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .dashboard import render_dashboard_html
from .epochs import DEFAULT_EPOCHS, DYNAMIC_SCENARIOS, run_epoch_scenario, run_epoch_suite
from .report import render_html_report
from .sim import (
    DEFAULT_KAPPA,
    DEFAULT_NUM_MINERS,
    DEFAULT_NUM_VALIDATORS,
    DEFAULT_SEED,
    MECHANISMS,
    SCENARIOS,
    run_simulation,
)


def _fmt(val: float | None, digits: int = 4) -> str:
    if val is None:
        return "   n/a"
    return f"{val:.{digits}f}"


def _print_summary(results: dict[str, Any]) -> None:
    meta = results["meta"]
    print(
        f"Yuma AttackLab v{meta['version']} | seed={meta['seed']} "
        f"| kappa={meta['kappa']:.2f} | miners={meta['num_miners']} "
        f"| validators={meta['num_validators']}"
    )
    print("-" * 116)
    header = (
        f"{'Scenario':<18} {'Mechanism':<26} {'Honest':>8} {'Attack':>8} "
        f"{'ROI':>7} {'Spearman':>9} {'Gini':>7} {'H-Trust':>8} {'A-Trust':>8}"
    )
    print(header)
    print("-" * 116)
    for scen_name, scen_data in results["scenarios"].items():
        for idx, mech in enumerate(MECHANISMS):
            m = scen_data["mechanisms"][mech]
            vt = m["validator_trust"]
            label = scen_name if idx == 0 else ""
            has_att_miners = scen_data["num_attacker_miners"] > 0
            att_share = m["attacker_reward_share"] if has_att_miners else None
            att_roi = m["attacker_roi"] if has_att_miners else None
            print(
                f"{label:<18} {mech:<26} "
                f"{m['honest_reward_share']:>8.4f} "
                f"{_fmt(att_share, 4):>8} "
                f"{_fmt(att_roi, 3):>7} "
                f"{m['spearman_rank_correlation']:>9.4f} "
                f"{m['gini_coefficient']:>7.4f} "
                f"{_fmt(vt['honest_mean'], 4):>8} "
                f"{_fmt(vt['attacker_mean'], 4):>8}"
            )
        print("-" * 116)

    breakpoints = results["collusion_sweep"]["breakpoints"]
    print("Collusion Ring Breakpoints (first attacker stake share where honest reward share < 0.50):")
    for mech in MECHANISMS:
        bp = breakpoints[mech]
        bp_str = f"{bp:.2f}" if bp is not None else "no breakpoint up to 0.80"
        print(f"  {mech:<26}: {bp_str}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m yuma_attacklab",
        description="Yuma AttackLab: simplified Yuma Consensus incentive attack simulator.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser(
        "run",
        help="Run simulation scenarios and write JSON + HTML report.",
    )
    run_parser.add_argument(
        "--scenario",
        default="all",
        choices=("all", *SCENARIOS),
        help="Scenario to run, or 'all' (default: all).",
    )
    run_parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Deterministic RNG seed (default: {DEFAULT_SEED}).",
    )
    run_parser.add_argument(
        "--kappa",
        type=float,
        default=DEFAULT_KAPPA,
        help=f"Yuma consensus stake threshold kappa in (0, 1] (default: {DEFAULT_KAPPA}).",
    )
    run_parser.add_argument(
        "--miners",
        type=int,
        default=DEFAULT_NUM_MINERS,
        help=f"Number of miners (default: {DEFAULT_NUM_MINERS}; try 256 for subnet scale).",
    )
    run_parser.add_argument(
        "--validators",
        type=int,
        default=DEFAULT_NUM_VALIDATORS,
        help=f"Number of validators (default: {DEFAULT_NUM_VALIDATORS}; try 64 for subnet scale).",
    )
    run_parser.add_argument(
        "--out-json",
        default="results.json",
        help="Path for JSON output (default: results.json).",
    )
    run_parser.add_argument(
        "--out-html",
        default="report.html",
        help="Path for self-contained HTML report (default: report.html).",
    )
    dash_parser = subparsers.add_parser(
        "dashboard",
        help="Generate the interactive slider dashboard.html (precomputed sweeps).",
    )
    dash_parser.add_argument("--seed", type=int, default=DEFAULT_SEED,
        help=f"Deterministic RNG seed (default: {DEFAULT_SEED}).")
    dash_parser.add_argument("--out", default="dashboard.html",
        help="Path for dashboard HTML output (default: dashboard.html).")
    ep = subparsers.add_parser(
        "epochs",
        help="Run multi-epoch dynamics (v4: bonds, commit-reveal, immunity) and write JSON.",
    )
    ep.add_argument("--scenario", default="all",
        choices=("all", *DYNAMIC_SCENARIOS),
        help="Dynamic scenario, or 'all' (default: all).")
    ep.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS,
        help=f"Number of epochs/tempos (default: {DEFAULT_EPOCHS}).")
    ep.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ep.add_argument("--kappa", type=float, default=DEFAULT_KAPPA)
    ep.add_argument("--miners", type=int, default=DEFAULT_NUM_MINERS)
    ep.add_argument("--validators", type=int, default=DEFAULT_NUM_VALIDATORS)
    ep.add_argument("--bond-alpha", type=float, default=0.1,
        help="Flat bonds EMA rate (default 0.1 = bonds_moving_avg 900000).")
    ep.add_argument("--liquid-alpha", action="store_true",
        help="Use liquid-alpha per-pair EMA rates (alpha_low 0.7, alpha_high 0.9).")
    ep.add_argument("--commit-reveal-delay", type=int, default=0,
        help="Epochs committed weights wait before applying (official default period 1; 0 = v3 behaviour).")
    ep.add_argument("--quality-shock-epoch", type=int, default=None,
        help="Epoch at which miner qualities rotate deterministically (makes delay measurable).")
    ep.add_argument("--immunity-epochs", type=int, default=0,
        help="Epochs a newcomer is immune from pruning (official 4096 blocks ~ 11 tempos).")
    ep.add_argument("--prune-interval", type=int, default=0,
        help="Every N epochs one newcomer registers and prunes the lowest-incentive prunable miner (0 = off).")
    ep.add_argument("--out-json", default="epochs.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        if not (0.0 < args.kappa <= 1.0):
            parser.error("--kappa must be in the interval (0, 1].")

        if args.miners < 6 or args.validators < 3:
            parser.error("--miners must be >= 6 and --validators >= 3.")
        results = run_simulation(
            scenario=args.scenario,
            seed=args.seed,
            kappa=args.kappa,
            n_miners=args.miners,
            n_validators=args.validators,
        )

        out_json = Path(args.out_json)
        out_html = Path(args.out_html)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_html.parent.mkdir(parents=True, exist_ok=True)

        out_json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        out_html.write_text(render_html_report(results), encoding="utf-8")

        _print_summary(results)
        print(f"\nWrote {out_json} and {out_html}")
        return 0

    if args.command == "epochs":
        if not (0.0 < args.kappa <= 1.0):
            parser.error("--kappa must be in the interval (0, 1].")
        if args.epochs < 1 or args.miners < 6 or args.validators < 3:
            parser.error("--epochs >= 1, --miners >= 6, --validators >= 3 required.")
        if not (0.0 < args.bond_alpha <= 1.0):
            parser.error("--bond-alpha must be in (0, 1].")
        if args.scenario == "all":
            results = run_epoch_suite(
                epochs=args.epochs, seed=args.seed, kappa=args.kappa,
                n_miners=args.miners, n_validators=args.validators,
                bond_alpha=args.bond_alpha, liquid_alpha=args.liquid_alpha,
                commit_reveal_delay=args.commit_reveal_delay,
                quality_shock_epoch=args.quality_shock_epoch,
                immunity_epochs=args.immunity_epochs,
                prune_interval=args.prune_interval)
            scenarios = results["scenarios"]
        else:
            one = run_epoch_scenario(
                args.scenario, epochs=args.epochs, seed=args.seed,
                kappa=args.kappa, n_miners=args.miners,
                n_validators=args.validators, bond_alpha=args.bond_alpha,
                liquid_alpha=args.liquid_alpha,
                commit_reveal_delay=args.commit_reveal_delay,
                quality_shock_epoch=args.quality_shock_epoch,
                immunity_epochs=args.immunity_epochs,
                prune_interval=args.prune_interval)
            results = {"meta": {"tool": "yuma_attacklab", "version": "4.0.0",
                                "mode": "multi_epoch", "seed": args.seed,
                                "epochs": args.epochs},
                       "scenarios": {args.scenario: one}}
            scenarios = results["scenarios"]
        out_json = Path(args.out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Yuma AttackLab v4.0.0 multi-epoch | seed={args.seed} "
              f"| epochs={args.epochs} | kappa={args.kappa:.2f} "
              f"| bond_alpha={args.bond_alpha} | liquid_alpha={args.liquid_alpha}")
        print("-" * 104)
        print(f"{'Scenario':<24} {'Capture':>8} {'CumHon':>8} {'CumAtt':>8} "
              f"{'CumAttDiv':>10} {'FinalHon':>9} {'FinalAttDiv':>12} {'FinalAttBond':>13}")
        for name, s in scenarios.items():
            f = s["final"]
            cap = s["time_to_capture_epoch"]
            print(f"{name:<24} {cap if cap is not None else '-':>8} "
                  f"{s['cumulative_honest_reward_share']:>8.4f} "
                  f"{_fmt(s['cumulative_attacker_reward_share'], 4):>8} "
                  f"{s['cumulative_attacker_dividend_share']:>10.4f} "
                  f"{f['honest_reward_share']:>9.4f} "
                  f"{f['attacker_dividend_share']:>12.4f} "
                  f"{f['attacker_bond_share']:>13.4f}")
        print(f"\nWrote {out_json}")
        return 0

    if args.command == "dashboard":
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_dashboard_html(seed=args.seed), encoding="utf-8")
        print(f"Wrote {out} (seed={args.seed})")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
