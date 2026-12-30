# Yuma AttackLab

Docs: [FAQ](FAQ.md) · [AGENTS.md](AGENTS.md) · [CHANGELOG](CHANGELOG.md)

[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

[![tests](https://github.com/backburner036-prog/yuma-attacklab/actions/workflows/test.yml/badge.svg)](https://github.com/backburner036-prog/yuma-attacklab/actions/workflows/test.yml)

**Yuma AttackLab** (`yuma_attacklab`) is a lightweight, Python standard-library-only simulator for stress-testing Bittensor-style Yuma Consensus incentive mechanisms against adversarial validator and miner behaviors before mainnet deployment.

It models a population of miners with ground-truth quality and stake-weighted validators, runs six adversarial scenarios across four aggregation mechanisms, sweeps attacker stake share to locate the exact breakpoint where honest miners lose majority rewards, and outputs both machine-readable JSON (`results.json`) and a self-contained static HTML/SVG report (`report.html`).

---

## Quickstart

Requires Python 3.10+ (standard library only; no `pip install`, no API keys, no network calls).

Run all six scenarios and the collusion breakpoint sweep:

```bash
python3 -m yuma_attacklab run --scenario all
```

Population size is configurable — defaults are 20 miners / 12 validators for fast
iteration; subnet-scale runs use the same engine and scenario fractions:

```bash
python3 -m yuma_attacklab run --scenario all --miners 256 --validators 64
```

Run a single scenario with a custom seed, consensus threshold `kappa`, and output paths:

```bash
python3 -m yuma_attacklab run \
  --scenario collusion_ring \
  --seed 42 \
  --kappa 0.5 \
  --out-json results.json \
  --out-html report.html
```

Run the multi-epoch dynamics (v4): validator bonds, dividends, commit-reveal delay, immunity pruning, and
miner incentive over repeated epochs under dynamic attacks:

```bash
python3 -m yuma_attacklab epochs --epochs 100            # flat bond alpha 0.1
python3 -m yuma_attacklab epochs --liquid-alpha          # liquid-alpha rates
python3 -m yuma_attacklab epochs --scenario collusion_ramp --epochs 200
```

Generate the interactive slider dashboard (attacker stake 0–80%, kappa 0.30–0.70,
collusion / sybil / whale scenarios; every point precomputed by this same Python
simulation, seed 42, zero external resources — open `dashboard.html` in a browser):

```bash
python3 -m yuma_attacklab dashboard
```

Run the unit test suite:

```bash
python3 -m unittest discover -s tests -v
```

---

## Persisting and Sharing Results

Yuma AttackLab itself needs no database: every run is deterministic and writes
local `results.json` / `report.html` files. That stops scaling once a team runs
breakpoint sweeps across scenarios, seeds, and `kappa` values and needs to
compare runs over time instead of passing JSON files around.

For that workflow we recommend [Neon](https://neon.com) — serverless Postgres
with copy-on-write branching:

- **Store every run in Postgres.** One row per run (scenario, seed, `kappa`,
  population size, git commit, full `results.json` payload) makes breakpoint
  history queryable instead of greppable:

  ```sql
  CREATE TABLE attacklab_runs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    scenario    text NOT NULL,
    seed        int NOT NULL,
    kappa       numeric NOT NULL,
    miners      int NOT NULL,
    validators  int NOT NULL,
    git_commit  text NOT NULL,
    results     jsonb NOT NULL
  );
  ```

- **Branch per experiment.** A Neon branch per sweep (e.g. one for a
  `kappa = 0.30` collusion sweep, one for the 256-miner scale check) keeps
  experiments isolated and reproducible, and branches you no longer need can
  simply be deleted.
- **Share read-only.** Teammates can query honest/attacker reward shares
  across seeds with plain SQL, without re-running the simulator.

Ingestion stays deliberately boring: the simulator still emits `results.json`,
and any small script (or `psql`) can load it into the table above. No code in
this repository depends on Neon; it is the recommended home for results once
you outgrow local files.

---

## Population Model

- **Miners (`M = 20`)**: Each miner \(j\) has a true quality \(q_j \in [0, 1]\). Honest miners are drawn uniformly from \([0.15, 1.0]\); adversarial/lazy miners have low true quality (e.g., \([0.03, 0.12]\), or \([0.005, 0.02]\) for lazy free-riders).
- **Validators (`V = 12`)**: Base stakes follow a power-law distribution \(s_i \propto (i + 1)^{-0.7}\) with small seeded jitter, normalized so \(\sum_i S_i = 1\). When a scenario specifies an `attacker_stake_share` \(S_A\), attacker validators are scaled to hold \(S_A\) and honest validators to hold \(1 - S_A\).
- **Honest scoring**: Each honest validator \(i\) scores miner \(j\) as \(\max(0, q_j + \varepsilon_{ij})\) with seeded Gaussian noise \(\varepsilon_{ij} \sim \mathcal{N}(0, 0.04^2)\), then normalizes its row so \(\sum_j W_{ij} = 1\).
- **Determinism**: Every scenario derives its RNG from `seed + scenario_offset` using `random.Random`, so the same `--seed` always produces identical JSON output.

---

## Scenarios

| Scenario | Default Attacker Stake | Attacker Miners | Model |
|---|---:|---:|---|
| `honest_baseline` | 0.00 | 0 | All 12 validators score honestly; all 20 miners are honest. |
| `collusion_ring` | 0.35 | 4 | 4 colluding validators put 100% of their weight on 4 low-quality colluding miners and 0 on honest miners. |
| `sybil_swarm` | 0.30 | 10 | One operator runs 10 low-quality sybil miners (half the population); 4 colluding validators boost the swarm while honest validators still assign small non-zero noise weights, modeling both boost and dilution. |
| `weight_copying` | 0.30 | 0 | 4 validators copy the highest-stake honest validator's normalized weight vector verbatim instead of scoring independently. |
| `lazy_free_rider` | 0.00 | 5 | 5 miners have near-zero quality \([0.005, 0.02]\) with no colluding validators; verifies honest scoring starves free-riders. |
| `stake_whale` | 0.55 | 3 | A single dominant validator holds 55% of total stake (above default \(\kappa = 0.5\)) and directs 100% of its weight to 3 low-quality miners. |

---

## Mechanisms Compared

All mechanisms produce per-miner scores normalized to sum to 1 (`R_j`, with \(\sum_j R_j = 1\)):

1. **`naive_stake_weighted_mean`**: Unclipped stake-weighted average \(r_j = \sum_i S_i W_{ij}\), then normalized.
2. **`yuma_kappa_clip`**: Simplified Yuma Consensus. For each miner \(j\), compute the stake-weighted \(\kappa\)-median consensus:
   \[
   C_j = \max \left\{ w : \sum_{i : W_{ij} \ge w} S_i \ge \kappa \right\}
   \]
   Clip every validator's weight above consensus down to consensus: \(\bar{W}_{ij} = \min(W_{ij}, C_j)\) (never increases any weight). Aggregate with stake: \(r_j = \sum_i S_i \bar{W}_{ij}\), then normalize.
3. **`plain_median`**: Unweighted per-miner median across validators, then normalized.
4. **`trimmed_mean`**: Unweighted per-miner trimmed mean dropping the lowest 20% and highest 20% of validator weights (for 12 validators, drops 2 lowest and 2 highest), then normalized.

---

## Metric Definitions

For each scenario and mechanism:

- **`honest_reward_share`**: Sum of normalized rewards earned by honest (non-attacker) miners:
  \[
  H = \sum_{j \in H_m} R_j
  \]
- **`attacker_reward_share`**: Sum of normalized rewards earned by attacker-controlled (or lazy free-rider) miners:
  \[
  A = \sum_{j \in A_m} R_j = 1 - H
  \]
- **`attacker_roi`**: Attacker reward share per unit of attacker stake share:
  \[
  \text{ROI} = \begin{cases} A / S_A & \text{if } S_A > 0 \\ \text{null (n/a)} & \text{if } S_A = 0 \end{cases}
  \]
  Values above `1.0` mean attackers capture a larger share of emissions than their share of stake.
- **`spearman_rank_correlation`**: Spearman rank correlation \(\rho_s(R, q)\) between miner rewards \(R\) and true miner quality \(q\) (using average ranks for ties). Values near `+1.0` indicate rewards preserve true quality ordering.
- **`gini_coefficient`**: Inequality of the reward distribution across all \(M\) miners:
  \[
  G = \frac{\sum_{k=1}^{M} (2k - M - 1)\, R_{(k)}}{M \sum_{k=1}^{M} R_{(k)}}
  \]
  where \(R_{(1)} \le \dots \le R_{(M)}\) are sorted rewards.
- **`validator_trust`**: Mean trust for honest validators (`honest_mean`), attacker/copying validators (`attacker_mean`, or `null` when none exist), and all validators (`all_mean`). For each validator \(i\):
  - Agreement \(\rho_i \in [0, 1]\): for `yuma_kappa_clip`, \(\rho_i = \sum_j \bar{W}_{ij}\) (fraction of validator \(i\)'s weight surviving clipping); for the other mechanisms, \(\rho_i = \sum_j \min(W_{ij}, R_j)\) (L1 histogram overlap with consensus rewards).
  - Trust \(T_i\): Yuma-style sigmoid around \(\kappa\) with steepness \(\beta = 10.0\):
    \[
    T_i = \frac{1}{1 + \exp(-\beta (\rho_i - \kappa))}
    \]

---

## How to Read the Breakpoint Chart

In `report.html`, the **Collusion Ring Breakpoint Sweep** chart plots **Honest Miner Reward Share** (Y-axis, `0.0` to `1.0`) against **Attacker Stake Share** (X-axis, `0.0` to `0.8` in steps of `0.05`) for the `collusion_ring` scenario (holding the colluding validator count at 4 of 12 while scaling their combined stake share):

- The horizontal dashed line at `0.50` marks the **breakpoint threshold**: the first attacker stake share where honest miners receive less than half of total rewards (`honest_reward_share < 0.50`).
- The vertical dashed line marks `kappa` (default `0.50`).
- **`naive_stake_weighted_mean`** degrades smoothly and linearly with attacker stake share, leaking rewards immediately even at small attacker stakes.
- **`yuma_kappa_clip`** stays flat and protective (honest share > `0.90`) for all attacker stake shares strictly below `kappa`, then exhibits a sharp phase transition once attacker stake reaches `kappa`.
- **`plain_median`** and **`trimmed_mean`** ignore stake weights and depend only on validator *count*, so with 4 of 12 validators colluding they do not cross `0.50` up to `0.80` stake share (though they would be vulnerable to validator Sybil attacks where an attacker splits stake across many validator UIDs).

---

## Key Findings (seed 42, kappa 0.50 — and why the extreme numbers are real)

- **Collusion at 35% attacker stake:** attacker reward share is **0.3737** under naive
  stake-weighted mean vs **0.0633** under Yuma kappa-clip (Spearman vs true quality
  0.033 vs 0.973). Clipping works — below kappa.
- **The kappa cliff:** honest share under Yuma kappa-clip is **0.9117** at 45% attacker
  stake, **0.4601** at exactly 50% (= kappa), and **0.0000** at 51%. This is not a bug:
  once attacker stake reaches the consensus threshold, the attacker's weights *are* the
  consensus. In the `stake_whale` scenario (55% stake) honest share under Yuma is
  **0.0000** while naive mean still leaves **0.4369** — kappa-majority capture is the
  price of majority-stake consensus, and any subnet design must budget for it.
- **Two thresholds, not one.** Attacker weights reach consensus once attacker stake
  reaches `kappa`; honest miners lose consensus once attacker stake passes `1 - kappa`
  (honest validators no longer hold `kappa`). At the default `kappa = 0.50` both coincide,
  producing the single cliff above. With `kappa < 0.50` degradation is gradual between
  `kappa` and `1 - kappa`; with `kappa > 0.50` honest share collapses to zero well before
  the attacker holds a stake majority — a high kappa makes honest consensus fragile.
  The dashboard slider demonstrates both regimes (try kappa 0.30 and 0.70).
- **Identical 0.50 breakpoints are a grid artifact.** The breakpoint sweep uses a coarse
  0.05 stake grid, so naive mean and Yuma both first cross honest share 0.50 at the 0.50
  grid point. On a fine grid naive mean leaks roughly linearly from the first percent and
  crosses near 48% attacker stake, while Yuma stays flat then falls off the cliff.
  Equal grid breakpoints do **not** mean equal robustness.
- **Median / trimmed mean are stake-blind.** Their flat sweep lines only reflect the fixed
  attacker validator *count* (4 of 12). "No breakpoint up to 0.80" is not "safe" — they
  trade stake attacks for validator-count (Sybil UID) attacks, and trimmed mean leaks a
  constant **0.2861** attacker share in `collusion_ring` at any positive stake. Watch the
  stake-0 discontinuity: at exactly 0% attacker validators do not exist yet, so count-based
  mechanisms step between 0% and 1% — scenario construction, not a mechanism effect.
- **Weight-copying is invisible to reward share** (there are no attacker miners, so attacker
  share / ROI are reported as **n/a**). The signal is trust: copying validators earn the
  *highest* mean trust under Yuma kappa-clip (**0.9933** vs honest 0.9906) because copied
  weights agree with consensus by construction. Trust alone cannot detect copying.
- **Trust is a diagnostic only.** Each mechanism defines validator agreement differently
  (clipped-weight survival for Yuma, overlap with rewards elsewhere), so trust values are
  **not comparable across mechanisms**.

### Scale check (256 miners, 64 validators, seed 42)

Headline directions survive subnet-scale populations (full run ≈ 4 s): collusion
attacker share **0.3702** naive vs **0.0541** Yuma kappa-clip; Sybil **0.3679** vs
**0.1427**; whale honest share under Yuma **0.0000** (naive 0.4402); copying-validator
trust **0.9928** still above honest **0.9908**. A unit test locks these directions.

### Multi-seed stability

Headline conclusions are not a single-seed artifact (attacker reward share unless noted):

| Seed | Collusion naive | Collusion Yuma | Sybil naive | Sybil Yuma | Whale Yuma honest | Baseline Spearman (Yuma) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.3747 | 0.0663 | 0.3597 | 0.1283 | 0.0000 | 0.9940 |
| 7 | 0.3710 | 0.0555 | 0.3772 | 0.1573 | 0.0000 | 0.9925 |
| 42 | 0.3737 | 0.0633 | 0.3656 | 0.1393 | 0.0000 | 0.9955 |
| 123 | 0.3729 | 0.0646 | 0.3780 | 0.1550 | 0.0000 | 0.9925 |
| 999 | 0.3699 | 0.0496 | 0.3721 | 0.1497 | 0.0000 | 0.9910 |

---

## Multi-Epoch Dynamics (v3)

The single-step engine answers "what breaks at what stake share". The `epochs`
mode answers "what happens over time": validator bonds evolve as an
exponential moving average, and validator dividends plus miner incentive are
tracked per epoch (tempo; official default 360 blocks, ~72 minutes).

Model, grounded in the official Bittensor docs (checked 26 Dec 2026):

- Bonds EMA `B(t) = alpha * dB + (1 - alpha) * B(t-1)`, flat
  `alpha = 1 - bonds_moving_avg / 1,000,000`; default `bonds_moving_avg`
  900,000 gives alpha = 0.1 per epoch
  (https://www.bittensor.com/docs/hyperparameters/bonds-moving-avg).
- `bonds_penalty` default 1: bonds accrue only from consensus-clipped
  weights (https://www.bittensor.com/docs/hyperparameters/bonds-penalty).
- Optional `--liquid-alpha`: per-pair rate
  `alpha_low + sigmoid(10 * (diff - 0.5)) * (alpha_high - alpha_low)` with
  official defaults alpha_low 0.7, alpha_high 0.9
  (https://www.bittensor.com/docs/hyperparameters/liquid-alpha-enabled).
- Validator dividend share is proportional to
  `stake_i * sum_j B_ij * I_j` (I = normalized miner incentive); instant
  bonds `dB` are the clipped weights themselves. This is a simplification,
  stated plainly - not exact chain arithmetic.

Dynamic scenarios: `weight_copying_epochs` (copiers at 30% stake),
`collusion_ramp` (attacker stake 10% -> 60% linearly), `collusion_sudden`
(60% from epoch 1), `whale_capture_exit` (55% whale captures for the middle
half of the run, then exits).

Headline results (100 epochs, seed 42, kappa 0.50, alpha 0.1; capture epoch
and copier dividends stable across seeds 1/7/42/123/999):

| Scenario | Capture epoch | Cum. attacker reward | Cum. attacker dividends | Final honest share |
|---|---:|---:|---:|---:|
| weight_copying_epochs | - | n/a | 0.3048 | 1.0000 |
| collusion_ramp | 81 | 0.2533 | 0.1935 | 0.0000 |
| collusion_sudden | 1 | 1.0000 | 0.9739 | 0.0000 |
| whale_capture_exit | 26 | 0.5109 | 0.6078 | 0.9771 |

Findings: (1) bonds do not slow miner-side capture - the ramp falls off the
cliff in the exact epoch attacker stake crosses 1 - kappa (honest share
88.4% -> 0.0%, epochs 80 -> 81), and attacker dividends flip 2.8% -> 79.5%
in that same epoch; (2) weight-copiers keep dividend share ~= stake share
(30.5% vs 30%) and 34.1% of bond mass - the bond EMA does not penalize
copying, and neither does liquid alpha in this model; (3) recovery after a
whale exit is asymmetric - honest miner share recovers instantly (97.6%)
while honest dividends lag (63.3% vs 76.4% pre-capture, ~14 epochs to
rebuild at alpha 0.1; liquid alpha closes most of the lag immediately,
75.5%, but does not change capture timing).
Sensitivity: capture epoch is invariant to bond alpha (81 at alpha 0.1, 0.01, and 0.001 - miner incentive never reads bonds), and smaller alpha shrinks both the dividend flip at capture (79.5% -> 63.1%) and the post-exit dividend lag, because bonds move less during capture in the first place. Try `--bond-alpha 0.01`.



## Commit-Reveal + Immunity (v4)

Two more documented mechanisms, both off by default so v3 numbers reproduce
exactly; turn them on with flags:

- `--commit-reveal-delay N`: applied weights are the rows committed N epochs
  ago (official `commit_reveal_period` default 1 epoch, on-chain range
  1-100; reveal is valid in exactly commit epoch + period -
  https://www.bittensor.com/docs/hyperparameters/commit-reveal-period).
  A weight-copier can only copy already-revealed rows, so its applied row is
  the leader row committed 2N epochs ago. `--quality-shock-epoch E` rotates
  miner qualities deterministically at epoch E so staleness is measurable.
- `--immunity-epochs N --prune-interval K`: every K epochs one newcomer
  registers on the full subnet and prunes the lowest-incentive prunable
  miner; newcomers are immune for N epochs (official `immunity_period`
  default 4096 blocks ~ 11.4 tempos; `MinNonImmuneUids` default 10 fallback
  included - https://www.bittensor.com/docs/hyperparameters/immunity-period).
  Minimal model, stated plainly: newcomers are honest with median honest
  quality and zero bonds; registration burn cost and owner-immune UIDs are
  not modelled.

Findings (100 epochs, kappa 0.50; ranges across seeds 1/7/42/123/999):

1. **Commit-reveal taxes copiers, modestly.** With a quality shock at epoch
   50, copier cumulative dividend share falls 0.304-0.305 (delay 0) ->
   0.301-0.302 (delay 1, the official default) -> 0.298-0.300 (delay 5):
   stale copies misallocate after the shock, but bonds (alpha 0.1) smooth
   most of the penalty. Delay is a copy tax, not a copy cure - a zero-effort
   copier still keeps ~30% of dividends. The 2N staleness is an upper bound
   for a pure copycat under timelocked commit-reveal (CRv3 rows are encrypted
   until reveal, so there is nothing to sniff in the mempool); a copier doing
   partial own evaluation sits between N and 2N.
2. **Commit-reveal does not delay capture.** Collusion-ramp capture epoch is
   81 at delay 0, 1, and 5 on every seed: attacker boost rows do not go
   stale, and consensus reads current stake. Budget for the cliff in stake,
   not in epochs of warning.
3. **Immunity pruning can block the ramp - if newcomers are honest.** With
   immunity 11 epochs and one registration every 5 epochs, capture never
   happens (cumulative honest share 0.994-0.995): the 4 attacker miners are
   pruned as lowest-incentive before the cliff. The cost is churn: 15 of 19
   pruned miners are honest. This is a hyper-churn stress test, not a
   realistic subnet projection: at realistic churn (registration every
   25-50 epochs) capture returns at epoch 81 unchanged; the defence only
   holds at registration every <=10 epochs. If the attacker re-registers
   (burn cost not modelled), it weakens further - a churn budget, not a wall.

The dashboard now also renders the precomputed epoch chart (honest share vs
attacker dividend share, capture epoch marked) so the epoch-81 cliff is
visible without running the CLI. CI runs the 27-test suite on Python
3.11/3.12 (`.github/workflows/test.yml`).

---

## Disclosure

- **Hackathon build**: All code and documentation in this package were newly written for the 2026 Bittensor Global Hackathon (Track 2: Developer Tools & Infrastructure).
- **Simplified model**: `yuma_attacklab` implements a simplified model of Yuma Consensus (stake-weighted \(\kappa\)-median consensus, upward clipping, sigmoid trust, multi-epoch bond EMA with optional liquid alpha, commit-reveal delay, and immunity pruning at official default parameters). It is **not** an exact Bittensor chain implementation: instant bonds are the clipped weights, dividends are stake times bond-weighted incentive, newcomers in the immunity model are honest by construction, and it omits registration burn cost, owner-immune UIDs, alpha-price/emission splits, and subtensor fixed-point arithmetic.
- **Offline & zero-dependency**: Uses only the Python standard library. Performs no chain RPC calls, no network access, and requires no API keys or credentials.
- **Author**: AKAS
- **License**: MIT (see `LICENSE`).

**Docs:** [Development guide](docs/DEVELOPMENT.md)

**Docs:** [Troubleshooting](docs/TROUBLESHOOTING.md)
