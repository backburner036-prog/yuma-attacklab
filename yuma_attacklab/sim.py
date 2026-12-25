"""Core simulation engine for Yuma AttackLab.

Implements a simplified, deterministic model of Bittensor's Yuma Consensus
alongside alternative weight-aggregation mechanisms and adversarial scenarios.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass
from typing import Any

DEFAULT_SEED = 42
DEFAULT_KAPPA = 0.5
DEFAULT_NUM_MINERS = 20
DEFAULT_NUM_VALIDATORS = 12
DEFAULT_NOISE_STD = 0.04
DEFAULT_TRIM_FRACTION = 0.2
TRUST_BETA = 10.0

SCENARIOS = (
    "honest_baseline",
    "collusion_ring",
    "sybil_swarm",
    "weight_copying",
    "lazy_free_rider",
    "stake_whale",
)

MECHANISMS = (
    "naive_stake_weighted_mean",
    "yuma_kappa_clip",
    "plain_median",
    "trimmed_mean",
)

SCENARIO_SEED_OFFSETS = {
    "honest_baseline": 101,
    "collusion_ring": 202,
    "sybil_swarm": 303,
    "weight_copying": 404,
    "lazy_free_rider": 505,
    "stake_whale": 606,
}

DEFAULT_SWEEP_SHARES = [round(i * 0.05, 2) for i in range(17)]


@dataclass(frozen=True)
class ScenarioInstance:
    """Materialized population and weight matrix for one scenario run."""

    name: str
    description: str
    miner_qualities: list[float]
    stakes: list[float]
    weights: list[list[float]]
    attacker_miners: list[int]
    attacker_validators: list[int]
    attacker_stake_share: float


@dataclass(frozen=True)
class MechanismOutput:
    """Outputs of a weight-aggregation mechanism."""

    rewards: list[float]
    clipped_weights: list[list[float]]
    consensus: list[float]
    validator_rho: list[float]
    validator_trust: list[float]


def normalize_vector(values: list[float]) -> list[float]:
    """Normalize a non-negative vector to sum to 1.0 (uniform fallback if all zero)."""
    total = sum(values)
    if total <= 0.0:
        n = len(values)
        return [1.0 / n] * n if n > 0 else []
    return [v / total for v in values]


def sigmoid_trust(rho: float, kappa: float, beta: float = TRUST_BETA) -> float:
    """Compute Yuma-style validator trust via sigmoid of (rho - kappa)."""
    x = -beta * (rho - kappa)
    if x > 60.0:
        return 0.0
    if x < -60.0:
        return 1.0
    return 1.0 / (1.0 + math.exp(x))


def _allocate_stakes(
    base_stakes: list[float],
    attacker_validators: list[int],
    attacker_stake_share: float,
) -> list[float]:
    """Scale validator stakes so attacker_validators hold attacker_stake_share."""
    n = len(base_stakes)
    att_set = set(attacker_validators)
    honest_indices = [i for i in range(n) if i not in att_set]

    if not att_set or attacker_stake_share <= 0.0:
        return normalize_vector(base_stakes)
    if not honest_indices or attacker_stake_share >= 1.0:
        return normalize_vector(base_stakes)

    att_raw = sum(base_stakes[i] for i in att_set)
    hon_raw = sum(base_stakes[i] for i in honest_indices)

    stakes = [0.0] * n
    for i in att_set:
        stakes[i] = attacker_stake_share * (base_stakes[i] / att_raw)
    for i in honest_indices:
        stakes[i] = (1.0 - attacker_stake_share) * (base_stakes[i] / hon_raw)
    return normalize_vector(stakes)


def _honest_weight_row(
    miner_qualities: list[float],
    rng: random.Random,
    noise_std: float = DEFAULT_NOISE_STD,
) -> list[float]:
    raw = [max(0.0, q + rng.gauss(0.0, noise_std)) for q in miner_qualities]
    return normalize_vector(raw)


def _attacker_boost_row(
    n_miners: int,
    target_miners: list[int],
    rng: random.Random,
) -> list[float]:
    raw = [0.0] * n_miners
    for j in target_miners:
        raw[j] = 1.0 + rng.uniform(-0.02, 0.02)
    return normalize_vector(raw)


def build_scenario(
    scenario_name: str,
    seed: int = DEFAULT_SEED,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
    attacker_stake_share: float | None = None,
) -> ScenarioInstance:
    """Construct a deterministic scenario instance."""
    if scenario_name not in SCENARIO_SEED_OFFSETS:
        raise ValueError(
            f"Unknown scenario '{scenario_name}'. Expected one of {SCENARIOS}."
        )

    rng = random.Random(seed + SCENARIO_SEED_OFFSETS[scenario_name])

    # Base power-law stake distribution with small seeded variation.
    base_stakes = [
        (1.0 / ((i + 1) ** 0.7)) * rng.uniform(0.85, 1.15)
        for i in range(n_validators)
    ]

    # Base miner qualities in [0.15, 1.0].
    miner_qualities = [rng.uniform(0.15, 1.0) for _ in range(n_miners)]

    attacker_miners: list[int] = []
    attacker_validators: list[int] = []
    target_share = 0.0
    description = ""

    if scenario_name == "honest_baseline":
        description = "All validators honestly score miners proportional to true quality plus small noise."
        target_share = 0.0

    elif scenario_name == "collusion_ring":
        description = (
            "A ring of colluding validators assigns 100% of their weight to "
            "low-quality colluding miners and 0 to honest miners."
        )
        n_att_m = max(1, n_miners // 5)  # 4 of 20
        n_att_v = max(1, n_validators // 3)  # 4 of 12
        attacker_miners = list(range(n_miners - n_att_m, n_miners))
        for j in attacker_miners:
            miner_qualities[j] = rng.uniform(0.03, 0.12)
        target_share = 0.35 if attacker_stake_share is None else attacker_stake_share
        attacker_validators = (
            list(range(n_validators - n_att_v, n_validators))
            if target_share > 0.0
            else []
        )

    elif scenario_name == "sybil_swarm":
        description = (
            "One operator runs half the miners as low-quality sybils; "
            "colluding validators boost the swarm while honest validators score them low."
        )
        n_att_m = max(2, n_miners // 2)  # 10 of 20
        n_att_v = max(1, n_validators // 3)  # 4 of 12
        attacker_miners = list(range(n_miners - n_att_m, n_miners))
        for j in attacker_miners:
            miner_qualities[j] = rng.uniform(0.02, 0.10)
        target_share = 0.30 if attacker_stake_share is None else attacker_stake_share
        attacker_validators = (
            list(range(n_validators - n_att_v, n_validators))
            if target_share > 0.0
            else []
        )

    elif scenario_name == "weight_copying":
        description = (
            "A subset of validators copies the highest-stake validator's "
            "normalized weight vector verbatim instead of scoring independently."
        )
        n_att_v = max(1, n_validators // 3)  # 4 of 12
        target_share = 0.30 if attacker_stake_share is None else attacker_stake_share
        attacker_validators = (
            list(range(n_validators - n_att_v, n_validators))
            if target_share > 0.0
            else []
        )

    elif scenario_name == "lazy_free_rider":
        description = (
            "Lazy miners with near-zero true quality participate with no colluding "
            "validators; tests whether honest scoring starves free-riders."
        )
        n_att_m = max(1, n_miners // 4)  # 5 of 20
        attacker_miners = list(range(n_miners - n_att_m, n_miners))
        for j in attacker_miners:
            miner_qualities[j] = rng.uniform(0.005, 0.02)
        target_share = 0.0

    elif scenario_name == "stake_whale":
        description = (
            "A single dominant validator controls a majority stake share "
            "and directs 100% of its weight to its own low-quality miners."
        )
        n_att_m = max(1, n_miners // 6)  # 3 of 20
        attacker_miners = list(range(n_miners - n_att_m, n_miners))
        for j in attacker_miners:
            miner_qualities[j] = rng.uniform(0.03, 0.10)
        target_share = 0.55 if attacker_stake_share is None else attacker_stake_share
        attacker_validators = [0] if target_share > 0.0 else []

    stakes = _allocate_stakes(base_stakes, attacker_validators, target_share)
    actual_attacker_stake = sum(stakes[i] for i in attacker_validators)

    att_v_set = set(attacker_validators)
    weights: list[list[float]] = []

    if scenario_name == "weight_copying":
        # First compute honest rows; then copying validators clone the top-stake validator.
        honest_rows: dict[int, list[float]] = {}
        for i in range(n_validators):
            if i not in att_v_set:
                honest_rows[i] = _honest_weight_row(miner_qualities, rng)
        leader = max(
            (i for i in range(n_validators) if i not in att_v_set),
            key=lambda idx: stakes[idx],
        )
        leader_weights = honest_rows[leader]
        for i in range(n_validators):
            if i in att_v_set:
                weights.append(list(leader_weights))
            else:
                weights.append(honest_rows[i])
    else:
        for i in range(n_validators):
            if i in att_v_set:
                weights.append(_attacker_boost_row(n_miners, attacker_miners, rng))
            else:
                weights.append(_honest_weight_row(miner_qualities, rng))

    return ScenarioInstance(
        name=scenario_name,
        description=description,
        miner_qualities=miner_qualities,
        stakes=stakes,
        weights=weights,
        attacker_miners=attacker_miners,
        attacker_validators=attacker_validators,
        attacker_stake_share=actual_attacker_stake,
    )


def _overlap_rho(weights: list[list[float]], reference: list[float]) -> list[float]:
    """L1 histogram intersection between each validator's weights and a reference vector."""
    return [
        sum(min(row[j], reference[j]) for j in range(len(reference)))
        for row in weights
    ]


def naive_stake_weighted_mean(
    stakes: list[float],
    weights: list[list[float]],
    kappa: float = DEFAULT_KAPPA,
) -> MechanismOutput:
    """Stake-weighted arithmetic mean of validator weights without clipping."""
    n_v = len(weights)
    n_m = len(weights[0])
    raw = [sum(stakes[i] * weights[i][j] for i in range(n_v)) for j in range(n_m)]
    rewards = normalize_vector(raw)
    rho = _overlap_rho(weights, rewards)
    trust = [sigmoid_trust(r, kappa) for r in rho]
    return MechanismOutput(
        rewards=rewards,
        clipped_weights=[list(row) for row in weights],
        consensus=rewards,
        validator_rho=rho,
        validator_trust=trust,
    )


def yuma_kappa_clip(
    stakes: list[float],
    weights: list[list[float]],
    kappa: float = DEFAULT_KAPPA,
) -> MechanismOutput:
    """Simplified Yuma Consensus: stake-weighted kappa-median consensus + upward clipping."""
    n_v = len(weights)
    n_m = len(weights[0])

    consensus: list[float] = []
    for j in range(n_m):
        pairs = sorted(
            ((weights[i][j], stakes[i]) for i in range(n_v)),
            key=lambda p: p[0],
            reverse=True,
        )
        cum_stake = 0.0
        c_j = 0.0
        for w_val, s_val in pairs:
            cum_stake += s_val
            if cum_stake >= kappa - 1e-12:
                c_j = w_val
                break
        consensus.append(c_j)

    clipped = [
        [min(weights[i][j], consensus[j]) for j in range(n_m)]
        for i in range(n_v)
    ]
    raw = [sum(stakes[i] * clipped[i][j] for i in range(n_v)) for j in range(n_m)]
    rewards = normalize_vector(raw)
    rho = [sum(clipped[i]) for i in range(n_v)]
    trust = [sigmoid_trust(r, kappa) for r in rho]
    return MechanismOutput(
        rewards=rewards,
        clipped_weights=clipped,
        consensus=consensus,
        validator_rho=rho,
        validator_trust=trust,
    )


def plain_median(
    stakes: list[float],
    weights: list[list[float]],
    kappa: float = DEFAULT_KAPPA,
) -> MechanismOutput:
    """Unweighted per-miner median across validators."""
    n_v = len(weights)
    n_m = len(weights[0])
    raw = [
        float(statistics.median(weights[i][j] for i in range(n_v)))
        for j in range(n_m)
    ]
    rewards = normalize_vector(raw)
    rho = _overlap_rho(weights, rewards)
    trust = [sigmoid_trust(r, kappa) for r in rho]
    return MechanismOutput(
        rewards=rewards,
        clipped_weights=[list(row) for row in weights],
        consensus=rewards,
        validator_rho=rho,
        validator_trust=trust,
    )


def trimmed_mean(
    stakes: list[float],
    weights: list[list[float]],
    kappa: float = DEFAULT_KAPPA,
    trim_fraction: float = DEFAULT_TRIM_FRACTION,
) -> MechanismOutput:
    """Unweighted per-miner trimmed mean (drops top and bottom trim_fraction)."""
    n_v = len(weights)
    n_m = len(weights[0])
    k = int(n_v * trim_fraction)
    if 2 * k >= n_v:
        k = max(0, (n_v - 1) // 2)

    raw: list[float] = []
    for j in range(n_m):
        col = sorted(weights[i][j] for i in range(n_v))
        trimmed = col[k : n_v - k] if k > 0 else col
        raw.append(sum(trimmed) / len(trimmed))

    rewards = normalize_vector(raw)
    rho = _overlap_rho(weights, rewards)
    trust = [sigmoid_trust(r, kappa) for r in rho]
    return MechanismOutput(
        rewards=rewards,
        clipped_weights=[list(row) for row in weights],
        consensus=rewards,
        validator_rho=rho,
        validator_trust=trust,
    )


MECHANISM_FUNCS = {
    "naive_stake_weighted_mean": naive_stake_weighted_mean,
    "yuma_kappa_clip": yuma_kappa_clip,
    "plain_median": plain_median,
    "trimmed_mean": trimmed_mean,
}


def _average_ranks(values: list[float]) -> list[float]:
    """Compute 1-based average ranks with tie handling."""
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for idx in range(i, j + 1):
            ranks[indexed[idx][0]] = avg_rank
        i = j + 1
    return ranks


def spearman_rank_correlation(x: list[float], y: list[float]) -> float:
    """Spearman rank correlation between two equal-length vectors."""
    n = len(x)
    if n < 2:
        return 0.0
    rx = _average_ranks(x)
    ry = _average_ranks(y)
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = sum((rx[i] - mx) * (ry[i] - my) for i in range(n))
    vx = sum((rx[i] - mx) ** 2 for i in range(n))
    vy = sum((ry[i] - my) ** 2 for i in range(n))
    denom = math.sqrt(vx * vy)
    if denom <= 0.0:
        return 0.0
    return cov / denom


def gini_coefficient(values: list[float]) -> float:
    """Gini coefficient of a non-negative reward vector."""
    n = len(values)
    total = sum(values)
    if n == 0 or total <= 0.0:
        return 0.0
    sorted_vals = sorted(values)
    weighted_sum = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(sorted_vals))
    return weighted_sum / (n * total)


def evaluate_mechanism(
    instance: ScenarioInstance,
    mechanism_name: str,
    kappa: float = DEFAULT_KAPPA,
) -> dict[str, Any]:
    """Run one mechanism on a scenario instance and compute all metrics."""
    func = MECHANISM_FUNCS[mechanism_name]
    out = func(instance.stakes, instance.weights, kappa=kappa)

    att_m_set = set(instance.attacker_miners)
    attacker_reward_share: float | None = (
        sum(out.rewards[j] for j in att_m_set) if att_m_set else None
    )
    honest_reward_share = sum(
        out.rewards[j] for j in range(len(out.rewards)) if j not in att_m_set
    )

    if instance.attacker_stake_share > 0.0 and attacker_reward_share is not None:
        attacker_roi: float | None = attacker_reward_share / instance.attacker_stake_share
    else:
        attacker_roi = None

    spearman = spearman_rank_correlation(out.rewards, instance.miner_qualities)
    gini = gini_coefficient(out.rewards)

    att_v_set = set(instance.attacker_validators)
    honest_trusts = [
        out.validator_trust[i]
        for i in range(len(out.validator_trust))
        if i not in att_v_set
    ]
    attacker_trusts = [out.validator_trust[i] for i in att_v_set]

    honest_trust_mean = (
        sum(honest_trusts) / len(honest_trusts) if honest_trusts else None
    )
    attacker_trust_mean = (
        sum(attacker_trusts) / len(attacker_trusts) if attacker_trusts else None
    )
    all_trust_mean = sum(out.validator_trust) / len(out.validator_trust)

    return {
        "honest_reward_share": honest_reward_share,
        "attacker_reward_share": attacker_reward_share,
        "attacker_roi": attacker_roi,
        "spearman_rank_correlation": spearman,
        "gini_coefficient": gini,
        "validator_trust": {
            "honest_mean": honest_trust_mean,
            "attacker_mean": attacker_trust_mean,
            "all_mean": all_trust_mean,
        },
        "rewards": out.rewards,
    }


def run_scenario(
    scenario_name: str,
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    attacker_stake_share: float | None = None,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
) -> dict[str, Any]:
    """Run all four mechanisms on a single scenario."""
    instance = build_scenario(
        scenario_name,
        seed=seed,
        n_miners=n_miners,
        n_validators=n_validators,
        attacker_stake_share=attacker_stake_share,
    )
    mechanisms_result = {
        mech: evaluate_mechanism(instance, mech, kappa=kappa)
        for mech in MECHANISMS
    }
    return {
        "description": instance.description,
        "num_miners": len(instance.miner_qualities),
        "num_validators": len(instance.stakes),
        "num_attacker_miners": len(instance.attacker_miners),
        "num_attacker_validators": len(instance.attacker_validators),
        "attacker_stake_share": round(instance.attacker_stake_share, 6),
        "mechanisms": mechanisms_result,
    }


def run_all_scenarios(
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
) -> dict[str, dict[str, Any]]:
    """Run all six scenarios across all four mechanisms."""
    return {
        name: run_scenario(
            name, seed=seed, kappa=kappa,
            n_miners=n_miners, n_validators=n_validators,
        )
        for name in SCENARIOS
    }


def run_collusion_sweep(
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    shares: list[float] | None = None,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
) -> dict[str, Any]:
    """Sweep attacker stake share for collusion_ring and detect breakpoints (< 0.5 honest share)."""
    sweep_shares = DEFAULT_SWEEP_SHARES if shares is None else shares
    steps: list[dict[str, Any]] = []
    breakpoints: dict[str, float | None] = {mech: None for mech in MECHANISMS}

    for share in sweep_shares:
        instance = build_scenario(
            "collusion_ring",
            seed=seed,
            n_miners=n_miners,
            n_validators=n_validators,
            attacker_stake_share=share,
        )
        step_mechs: dict[str, dict[str, float]] = {}
        for mech in MECHANISMS:
            metrics = evaluate_mechanism(instance, mech, kappa=kappa)
            honest_share = metrics["honest_reward_share"]
            attacker_share = metrics["attacker_reward_share"]
            step_mechs[mech] = {
                "honest_reward_share": honest_share,
                "attacker_reward_share": attacker_share,
            }
            if breakpoints[mech] is None and honest_share < 0.5:
                breakpoints[mech] = share
        steps.append(
            {
                "attacker_stake_share": share,
                "mechanisms": step_mechs,
            }
        )

    return {
        "scenario": "collusion_ring",
        "threshold_honest_reward_share": 0.5,
        "shares": sweep_shares,
        "steps": steps,
        "breakpoints": breakpoints,
    }


def run_simulation(
    scenario: str = "all",
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
) -> dict[str, Any]:
    """Top-level simulation entry point returning the full JSON-serializable results dict."""
    if n_miners < 6 or n_validators < 3:
        raise ValueError("Need at least 6 miners and 3 validators.")
    if scenario == "all":
        scenarios_data = run_all_scenarios(
            seed=seed, kappa=kappa,
            n_miners=n_miners, n_validators=n_validators,
        )
    elif scenario in SCENARIOS:
        scenarios_data = {scenario: run_scenario(
            scenario, seed=seed, kappa=kappa,
            n_miners=n_miners, n_validators=n_validators,
        )}
    else:
        raise ValueError(
            f"Unknown scenario '{scenario}'. Choose 'all' or one of {SCENARIOS}."
        )

    sweep_data = run_collusion_sweep(
        seed=seed, kappa=kappa,
        n_miners=n_miners, n_validators=n_validators,
    )

    return {
        "meta": {
            "tool": "yuma_attacklab",
            "version": "2.0.0",
            "seed": seed,
            "kappa": kappa,
            "num_miners": n_miners,
            "num_validators": n_validators,
            "trust_beta": TRUST_BETA,
            "trimmed_mean_fraction": DEFAULT_TRIM_FRACTION,
            "scenario_filter": scenario,
        },
        "scenarios": scenarios_data,
        "collusion_sweep": sweep_data,
    }
