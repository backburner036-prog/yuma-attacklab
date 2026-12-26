"""Multi-epoch dynamics for Yuma AttackLab (v4).

Models the epoch-to-epoch state that the single-step simulator (sim.py)
deliberately omitted: validator bonds as an exponential moving average,
validator dividends, and miner incentive evolving over repeated epochs
(tempos) under three dynamic attack schedules.

Grounding (official Bittensor docs, checked 26 Dec 2026):
- Bonds EMA: B(t) = alpha * dB + (1 - alpha) * B(t-1) with flat
  alpha = 1 - bonds_moving_avg / 1,000,000; default bonds_moving_avg
  900,000 gives alpha = 0.1 per epoch.
  https://www.bittensor.com/docs/hyperparameters/bonds-moving-avg
- bonds_penalty default 1: bonds accrue only from consensus-clipped
  weights, weights_for_bonds = (1-penalty)*weights + penalty*clipped.
  https://www.bittensor.com/docs/hyperparameters/bonds-penalty
- kappa default 0.5 (stored 32767/65535): stake-weighted median consensus,
  weights above consensus clipped down.
  https://www.bittensor.com/docs/hyperparameters/kappa
- tempo default 360 blocks (~72 minutes): one Yuma epoch per tempo.
  https://www.bittensor.com/docs/hyperparameters/tempo
- Liquid alpha (optional mode): per-pair alpha =
  alpha_low + sigmoid(steepness/100 * (diff - 0.5)) * (alpha_high-alpha_low),
  defaults alpha_low=0.7, alpha_high=0.9, steepness stored 1000 (slope 10).
  https://www.bittensor.com/docs/hyperparameters/liquid-alpha-enabled
  https://www.bittensor.com/docs/hyperparameters/alpha-low
  https://www.bittensor.com/docs/hyperparameters/alpha-high
  https://www.bittensor.com/docs/hyperparameters/alpha-sigmoid-steepness

Simplifications kept explicit (not exact chain behaviour):
- Instant bond dB_ij is the clipped weight itself (weights_for_bonds at
  penalty=1); stake enters dividends, not the bond matrix.
- Validator dividend share is proportional to stake_i * sum_j B_ij * I_j
  where I is the normalized miner incentive of the current epoch.
- Miner qualities are fixed unless a deterministic quality shock is
  scheduled; honest weight rows are redrawn each epoch with the same
  noise model as sim.py. No alpha-price/emission split.

v4 additions (official Bittensor docs, checked 26 Dec 2026):
- commit_reveal_period default 1 epoch (on-chain range 1-100): weights
  committed in epoch e are revealed/applied in exactly epoch e+period;
  earlier reveal fails, later commits expire.
  https://www.bittensor.com/docs/hyperparameters/commit-reveal-period
  Model: applied weights are the rows committed `delay` epochs ago. A
  weight-copier can only copy already-revealed rows, so its applied row
  is the leader row committed `2*delay` epochs ago (stale twice over).
- immunity_period default 4096 blocks (~13.7 h; ~11.4 tempos at 360
  blocks): a newly registered neuron cannot be pruned while
  current_block - registration_block < immunity_period. On a full
  subnet each registration prunes the lowest-emission non-immune UID
  (MinNonImmuneUids default 10: below that, the lowest-emission immune
  UID is pruned instead).
  https://www.bittensor.com/docs/hyperparameters/immunity-period
  Model (minimal, explicit): every `prune_interval` epochs one honest
  newcomer registers and prunes the lowest-incentive prunable miner;
  the newcomer inherits the slot with median honest quality, zero
  bonds, age 0. Registration burn cost and owner-immune UIDs are not
  modelled.
"""

from __future__ import annotations

import math
import random
from typing import Any

from .sim import (
    DEFAULT_KAPPA,
    DEFAULT_NOISE_STD,
    DEFAULT_NUM_MINERS,
    DEFAULT_NUM_VALIDATORS,
    DEFAULT_SEED,
    _allocate_stakes,
    _attacker_boost_row,
    _honest_weight_row,
    build_scenario,
    normalize_vector,
    yuma_kappa_clip,
)

# Official defaults (see module docstring for sources).
BONDS_MOVING_AVG_DEFAULT = 900_000
BOND_ALPHA_DEFAULT = round(1.0 - BONDS_MOVING_AVG_DEFAULT / 1_000_000, 10)  # 0.1
BONDS_PENALTY_DEFAULT = 1.0
TEMPO_BLOCKS_DEFAULT = 360
ALPHA_LOW_DEFAULT = 0.7
ALPHA_HIGH_DEFAULT = 0.9
ALPHA_STEEPNESS_DEFAULT = 10.0  # stored 1000, divided by 100

DEFAULT_EPOCHS = 100
COMMIT_REVEAL_PERIOD_DEFAULT = 1  # epochs, official default
IMMUNITY_PERIOD_BLOCKS_DEFAULT = 4096  # ~11.4 tempos at 360 blocks
MIN_NON_IMMUNE_UIDS_DEFAULT = 10

DYNAMIC_SCENARIOS = (
    "weight_copying_epochs",
    "collusion_ramp",
    "collusion_sudden",
    "whale_capture_exit",
)


def _liquid_alpha(diff: float) -> float:
    """Per-pair liquid-alpha EMA rate for deviation diff in [0, 1]."""
    d = min(1.0, max(0.0, diff))
    sig = 1.0 / (1.0 + math.exp(-ALPHA_STEEPNESS_DEFAULT * (d - 0.5)))
    return ALPHA_LOW_DEFAULT + sig * (ALPHA_HIGH_DEFAULT - ALPHA_LOW_DEFAULT)


def _stake_schedule(
    scenario: str, epoch: int, epochs: int
) -> float:
    """Attacker stake share at a 1-based epoch for each dynamic scenario."""
    if scenario == "weight_copying_epochs":
        return 0.30
    if scenario == "collusion_ramp":
        # Linear ramp 0.10 -> 0.60 across the run.
        if epochs <= 1:
            return 0.60
        return 0.10 + 0.50 * (epoch - 1) / (epochs - 1)
    if scenario == "collusion_sudden":
        return 0.60
    if scenario == "whale_capture_exit":
        # Honest first quarter, whale capture middle half, exit last quarter.
        if epoch <= epochs // 4:
            return 0.0
        if epoch <= (3 * epochs) // 4:
            return 0.55
        return 0.0
    raise ValueError(f"Unknown dynamic scenario '{scenario}'.")


_BASE_SCENARIO = {
    "weight_copying_epochs": "weight_copying",
    "collusion_ramp": "collusion_ring",
    "collusion_sudden": "collusion_ring",
    "whale_capture_exit": "stake_whale",
}


def run_epoch_scenario(
    scenario: str,
    epochs: int = DEFAULT_EPOCHS,
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
    bond_alpha: float = BOND_ALPHA_DEFAULT,
    liquid_alpha: bool = False,
    commit_reveal_delay: int = 0,
    quality_shock_epoch: int | None = None,
    immunity_epochs: int = 0,
    prune_interval: int = 0,
) -> dict[str, Any]:
    """Run one dynamic scenario over repeated epochs.

    Returns per-epoch series plus summary metrics (cumulative shares,
    time-to-capture, final bond/dividend shares).
    """
    if scenario not in DYNAMIC_SCENARIOS:
        raise ValueError(
            f"Unknown dynamic scenario '{scenario}'. Expected {DYNAMIC_SCENARIOS}."
        )
    if epochs < 1:
        raise ValueError("epochs must be >= 1")
    if not (0.0 < bond_alpha <= 1.0):
        raise ValueError("bond_alpha must be in (0, 1]")
    if commit_reveal_delay < 0 or immunity_epochs < 0 or prune_interval < 0:
        raise ValueError("delay/immunity/prune_interval must be >= 0")
    if quality_shock_epoch is not None and not (1 <= quality_shock_epoch <= epochs):
        raise ValueError("quality_shock_epoch must be within the run")

    base_name = _BASE_SCENARIO[scenario]
    # Fixed population (qualities, attacker sets, base stakes) from epoch 1.
    base = build_scenario(
        base_name, seed=seed, n_miners=n_miners, n_validators=n_validators,
        attacker_stake_share=_stake_schedule(scenario, 1, epochs) or None,
    )
    qualities = list(base.miner_qualities)
    att_miners = set(base.attacker_miners)
    att_validators = list(base.attacker_validators)
    att_v_set = set(att_validators)
    # Recover base stakes: rebuild with zero attacker share is not possible
    # for every scenario, so re-derive proportions from a neutral build.
    neutral = build_scenario(
        base_name, seed=seed, n_miners=n_miners, n_validators=n_validators,
        attacker_stake_share=0.0,
    )
    base_stakes = neutral.stakes
    if scenario == "whale_capture_exit":
        att_validators = [0]
        att_v_set = {0}

    bonds = [[0.0] * n_miners for _ in range(n_validators)]
    committed_history: list[list[list[float]]] = []  # rows committed per epoch
    miner_age = [immunity_epochs + 1] * n_miners  # incumbents non-immune
    deregistered = {"honest": 0, "attacker": 0, "immune_fallback": 0}
    shock_applied = False
    series: list[dict[str, Any]] = []
    cum_honest = 0.0
    cum_attacker = 0.0
    cum_att_dividends = 0.0
    cum_hon_dividends = 0.0
    time_to_capture: int | None = None

    for epoch in range(1, epochs + 1):
        share = _stake_schedule(scenario, epoch, epochs)
        stakes = _allocate_stakes(base_stakes, att_validators, share)
        rng = random.Random(seed * 100003 + epoch * 977 + len(scenario))

        weights: list[list[float]] = []
        if scenario == "weight_copying_epochs":
            honest_rows = {
                i: _honest_weight_row(qualities, rng)
                for i in range(n_validators) if i not in att_v_set
            }
            leader = max(honest_rows, key=lambda i: stakes[i])
            for i in range(n_validators):
                weights.append(
                    list(honest_rows[leader]) if i in att_v_set
                    else honest_rows[i]
                )
        else:
            for i in range(n_validators):
                if i in att_v_set and share > 0.0:
                    weights.append(
                        _attacker_boost_row(n_miners, sorted(att_miners), rng)
                    )
                else:
                    weights.append(_honest_weight_row(qualities, rng))

        if quality_shock_epoch == epoch and not shock_applied:
            # Deterministic quality rotation: yesterday's best miners are
            # no longer best, so stale (copied/delayed) rows misallocate.
            k = max(1, n_miners // 2)
            qualities = qualities[k:] + qualities[:k]
            shock_applied = True
        committed_history.append([list(r) for r in weights])
        if commit_reveal_delay > 0:
            src = max(0, epoch - 1 - commit_reveal_delay)
            applied = [list(r) for r in committed_history[src]]
            if scenario == "weight_copying_epochs":
                # Copier sees only revealed rows: leader row committed
                # 2*delay ago, then its own commit waits another delay.
                src2 = max(0, epoch - 1 - 2 * commit_reveal_delay)
                leader_row = committed_history[src2][leader]
                for i in att_validators:
                    applied[i] = list(leader_row)
            weights = applied
        out = yuma_kappa_clip(stakes, weights, kappa=kappa)
        incentive = out.rewards
        clipped = out.clipped_weights  # weights_for_bonds at penalty=1

        # Bonds EMA update.
        for i in range(n_validators):
            for j in range(n_miners):
                if liquid_alpha:
                    if clipped[i][j] >= bonds[i][j]:
                        diff = weights[i][j] - out.consensus[j]
                    else:
                        diff = bonds[i][j] - weights[i][j]
                    a = _liquid_alpha(diff)
                else:
                    a = bond_alpha
                bonds[i][j] = a * clipped[i][j] + (1.0 - a) * bonds[i][j]

        # Dividends: stake_i * sum_j B_ij * I_j, normalized to shares.
        raw_div = [
            stakes[i] * sum(bonds[i][j] * incentive[j] for j in range(n_miners))
            for i in range(n_validators)
        ]
        dividends = normalize_vector(raw_div)
        bond_mass = [sum(bonds[i]) for i in range(n_validators)]
        bond_shares = normalize_vector(bond_mass)

        honest_share = sum(
            incentive[j] for j in range(n_miners) if j not in att_miners
        )
        attacker_share = (
            sum(incentive[j] for j in att_miners) if att_miners else None
        )
        att_div = sum(dividends[i] for i in att_v_set)
        hon_div = sum(
            dividends[i] for i in range(n_validators) if i not in att_v_set
        )
        att_bond = sum(bond_shares[i] for i in att_v_set)
        hon_bond = sum(
            bond_shares[i] for i in range(n_validators) if i not in att_v_set
        )
        cum_honest += honest_share
        if attacker_share is not None:
            cum_attacker += attacker_share
        cum_att_dividends += att_div
        cum_hon_dividends += hon_div
        if time_to_capture is None and honest_share < 0.5:
            time_to_capture = epoch

        series.append({
            "epoch": epoch,
            "attacker_stake_share": round(share, 6),
            "honest_reward_share": honest_share,
            "attacker_reward_share": attacker_share,
            "attacker_dividend_share": att_div,
            "honest_dividend_share": hon_div,
            "attacker_bond_share": att_bond,
            "honest_bond_share": hon_bond,
            "honest_trust_mean": (
                sum(out.validator_trust[i] for i in range(n_validators)
                    if i not in att_v_set)
                / max(1, n_validators - len(att_v_set))
            ),
            "attacker_trust_mean": (
                sum(out.validator_trust[i] for i in att_v_set)
                / len(att_v_set) if att_v_set else None
            ),
            "deregistered_honest": deregistered["honest"],
            "deregistered_attacker": deregistered["attacker"],
        })
        miner_age = [a + 1 for a in miner_age]
        if prune_interval > 0 and epoch % prune_interval == 0 and epoch < epochs:
            non_immune = [j for j in range(n_miners)
                          if miner_age[j] > immunity_epochs]
            if len(non_immune) > MIN_NON_IMMUNE_UIDS_DEFAULT:
                pool = non_immune
            else:  # chain fallback: prune lowest-emission immune UID
                pool = list(range(n_miners))
                deregistered["immune_fallback"] += 1
            victim = min(pool, key=lambda j: (incentive[j], j))
            deregistered["attacker" if victim in att_miners else "honest"] += 1
            att_miners.discard(victim)
            honest_q = sorted(qualities[j] for j in range(n_miners)
                              if j not in att_miners)
            qualities[victim] = honest_q[len(honest_q) // 2] if honest_q else 0.5
            miner_age[victim] = 0
            for i in range(n_validators):
                bonds[i][victim] = 0.0

    last = series[-1]
    return {
        "scenario": scenario,
        "base_scenario": base_name,
        "epochs": epochs,
        "seed": seed,
        "kappa": kappa,
        "bond_alpha": bond_alpha,
        "liquid_alpha": liquid_alpha,
        "num_miners": n_miners,
        "num_validators": n_validators,
        "num_attacker_miners": len(att_miners),
        "num_attacker_validators": len(att_v_set),
        "time_to_capture_epoch": time_to_capture,
        "cumulative_honest_reward_share": cum_honest / epochs,
        "cumulative_attacker_reward_share": (
            cum_attacker / epochs if att_miners else None
        ),
        "cumulative_attacker_dividend_share": cum_att_dividends / epochs,
        "cumulative_honest_dividend_share": cum_hon_dividends / epochs,
        "commit_reveal_delay": commit_reveal_delay,
        "quality_shock_epoch": quality_shock_epoch,
        "immunity_epochs": immunity_epochs,
        "prune_interval": prune_interval,
        "deregistered": deregistered,
        "final": last,
        "series": series,
    }


def run_epoch_suite(
    epochs: int = DEFAULT_EPOCHS,
    seed: int = DEFAULT_SEED,
    kappa: float = DEFAULT_KAPPA,
    n_miners: int = DEFAULT_NUM_MINERS,
    n_validators: int = DEFAULT_NUM_VALIDATORS,
    bond_alpha: float = BOND_ALPHA_DEFAULT,
    liquid_alpha: bool = False,
    commit_reveal_delay: int = 0,
    quality_shock_epoch: int | None = None,
    immunity_epochs: int = 0,
    prune_interval: int = 0,
) -> dict[str, Any]:
    """Run all dynamic scenarios; top-level JSON-serializable dict."""
    if n_miners < 6 or n_validators < 3:
        raise ValueError("Need at least 6 miners and 3 validators.")
    scenarios = {
        name: run_epoch_scenario(
            name, epochs=epochs, seed=seed, kappa=kappa,
            n_miners=n_miners, n_validators=n_validators,
            bond_alpha=bond_alpha, liquid_alpha=liquid_alpha,
            commit_reveal_delay=commit_reveal_delay,
            quality_shock_epoch=quality_shock_epoch,
            immunity_epochs=immunity_epochs, prune_interval=prune_interval,
        )
        for name in DYNAMIC_SCENARIOS
    }
    return {
        "meta": {
            "tool": "yuma_attacklab",
            "version": "4.0.0",
            "mode": "multi_epoch",
            "seed": seed,
            "kappa": kappa,
            "epochs": epochs,
            "tempo_blocks_default": TEMPO_BLOCKS_DEFAULT,
            "bonds_moving_avg_default": BONDS_MOVING_AVG_DEFAULT,
            "bond_alpha": bond_alpha,
            "bonds_penalty": BONDS_PENALTY_DEFAULT,
            "liquid_alpha": liquid_alpha,
            "commit_reveal_delay": commit_reveal_delay,
            "quality_shock_epoch": quality_shock_epoch,
            "immunity_epochs": immunity_epochs,
            "prune_interval": prune_interval,
            "num_miners": n_miners,
            "num_validators": n_validators,
        },
        "scenarios": scenarios,
    }
