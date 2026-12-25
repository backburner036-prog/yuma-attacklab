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

    if args.command == "dashboard":
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_dashboard_html(seed=args.seed), encoding="utf-8")
        print(f"Wrote {out} (seed={args.seed})")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
