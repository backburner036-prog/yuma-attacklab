"""Yuma AttackLab: simplified Yuma Consensus incentive attack simulator."""

from .sim import (
    DEFAULT_KAPPA,
    DEFAULT_SEED,
    MECHANISMS,
    SCENARIOS,
    run_all_scenarios,
    run_collusion_sweep,
    run_scenario,
    run_simulation,
    yuma_kappa_clip,
)

__all__ = [
    "DEFAULT_KAPPA",
    "DEFAULT_SEED",
    "MECHANISMS",
    "SCENARIOS",
    "run_all_scenarios",
    "run_collusion_sweep",
    "run_scenario",
    "run_simulation",
    "yuma_kappa_clip",
]

__version__ = "2.0.0"
