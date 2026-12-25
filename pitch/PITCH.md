# Yuma AttackLab

**One-liner:** An offline stress-test lab that shows subnet designers exactly how much attacker stake it takes to steal honest miners' rewards — before mainnet, not after.

**Track:** Developer Tools & Infrastructure (Track 2)
**Author:** AKAS
**Status:** Working prototype. Python standard library only, zero dependencies, zero network calls, deterministic seeds, 16/16 unit tests passing.

---

## Problem

Every Bittensor subnet lives or dies by its incentive mechanism. Validators score miners, Yuma Consensus aggregates those scores stake-weighted, and emissions follow. But the failure modes are adversarial, not accidental:

- A **collusion ring** of validators can inflate low-quality miners they control.
- One operator can run a **Sybil swarm** of cheap, low-quality miners.
- Validators can **copy weights** instead of doing independent evaluation.
- **Lazy free-riders** can harvest emissions for near-zero work.
- A single **stake whale** can capture consensus outright.

Today a subnet designer who wants to know "at what attacker stake share does my mechanism break?" has two bad options: reason about it on paper, or find out live with real emissions. Dashboards and explorers show what already happened on-chain. Nothing in the standard toolkit answers the pre-launch what-if question with numbers.

## Solution

Yuma AttackLab is a local simulator and attack-scenario library for incentive mechanisms. It models miners with ground-truth quality and stake-weighted validators (defaults 20/12 for fast iteration; population is configurable and headline results are verified at 256 miners / 64 validators), runs six adversarial scenarios across four aggregation mechanisms, sweeps attacker stake share from 0% to 80%, and reports where honest miners lose their rewards — the breakpoint — for each mechanism.

Six scenarios: honest baseline, collusion ring, Sybil swarm, weight-copying, lazy free-rider, stake whale.

Four mechanisms compared head-to-head:

1. **Naive stake-weighted mean** — unclipped aggregation.
2. **Yuma kappa-clip** — stake-weighted kappa-median consensus; every weight above consensus is clipped down to it, never up.
3. **Plain median** — unweighted per-miner median.
4. **Trimmed mean** — unweighted, dropping the lowest and highest 20% of validator weights.

Metrics per scenario and mechanism: honest reward share, attacker reward share, attacker ROI (reward share per unit of attacker stake), Spearman rank correlation between rewards and true miner quality, Gini coefficient, and validator trust.

Outputs: machine-readable JSON (plus a programmatic `run_simulation()` Python API returning the same dict, for CI assertions), a self-contained HTML/SVG report, and an interactive slider dashboard (attacker stake 0–80% on a 1% grid, kappa 0.30–0.70 on a labeled 0.05 nearest-grid, collusion/Sybil/whale) where every plotted point is precomputed by the same Python simulation — the browser only renders, it never invents numbers. Scope, stated plainly: this is a single-step aggregation-layer stress test. It isolates how the aggregation rule itself behaves under attack; it does not forecast multi-epoch emission dynamics.

## Key findings (seed 42, kappa 0.50, 20 miners, 12 validators)

- **Collusion at 35% attacker stake:** attackers capture **37.37%** of rewards under naive stake-weighted mean, but only **6.33%** under Yuma kappa-clip. Spearman correlation with true quality collapses to 0.033 under naive mean and holds at 0.973 under kappa-clip. Clipping works — below kappa.
- **The kappa cliff:** honest reward share under kappa-clip is **91.17%** at 45% attacker stake, **46.01%** at exactly 50%, and **0.00%** at 51%. In the stake-whale scenario (55% stake) honest share under Yuma is **0.00%** while naive mean still leaves **43.69%**. This is not a bug: once attacker stake reaches the consensus threshold, the attacker's weights *are* the consensus. Kappa-majority capture is the price of majority-stake consensus, and any subnet design must budget for it.
- **Two thresholds, not one.** Attacker weights reach consensus once attacker stake reaches kappa; honest miners lose consensus once attacker stake passes 1 − kappa, because honest validators no longer hold kappa themselves. At the default kappa = 0.50 the two coincide, producing the single cliff. Below 0.50, degradation is gradual between the thresholds; above 0.50, honest share collapses to zero *before* the attacker holds a stake majority. A high kappa makes honest consensus fragile — a design trade-off the dashboard slider demonstrates directly.
- **Sybil swarm at 30% attacker stake** (half the miner population is one operator's low-quality Sybils): attacker share **36.56%** under naive mean vs **13.93%** under kappa-clip.
- **Weight-copying is invisible to reward share** — there are no attacker miners, so the signal is trust: copying validators earn the *highest* mean trust under kappa-clip (**0.9933** vs honest **0.9906**), because copied weights agree with consensus by construction. Trust alone cannot detect copying.
- **Median and trimmed mean are stake-blind.** They look flat in stake sweeps only because attacker validator *count* is fixed (4 of 12); "no breakpoint up to 80% stake" is not "safe" — they trade stake attacks for validator-count (Sybil UID) attacks, and trimmed mean leaks a constant **28.61%** attacker share in the collusion scenario at any positive stake.
- **Lazy free-riders** with near-zero quality are starved to **0.89%** of rewards under kappa-clip with honest scoring.

Scale check at **256 miners / 64 validators** (seed 42, full run ≈ 4 seconds): collusion attacker share **37.02%** naive vs **5.41%** kappa-clip; Sybil **36.79%** vs **14.27%**; whale honest share **0.00%** under Yuma; copier trust **0.9928** still above honest **0.9908**. The findings are not small-population artifacts, and a unit test locks the directions at that scale.

These are not single-seed artifacts. Across seeds 1, 7, 42, 123, 999: collusion attacker share stays **37.0–37.5%** under naive mean vs **5.0–6.6%** under kappa-clip; Sybil attacker share stays **36.0–37.8%** vs **12.8–15.7%**; whale honest share under Yuma is **0.00%** on every seed; honest-baseline Spearman under Yuma stays **0.991–0.996**.

## Why Bittensor, why this track

Track 2 explicitly asks for testing frameworks that simulate network conditions locally to stress-test miners, validators, and edge cases, and for performance-evaluation tooling. That is exactly this: a local, deterministic, zero-dependency stress harness for the one component every subnet must get right — its incentive mechanism, which is also the most heavily weighted judging dimension in this hackathon. It needs no chain access, no API keys, and no testnet deployment, so any subnet team can run it in CI on every mechanism change.

## Differentiation

- **Monitors and explorers are post-launch.** They observe live subnets. AttackLab is pre-launch: it answers "what breaks, at what stake share" before emissions are at risk.
- **Attack-scenario library, not a single demo.** Six named adversarial behaviors with a shared metric suite, so mechanism variants are compared on identical attacks.
- **Breakpoint analysis with honest caveats.** The tool explains its own artifacts — identical 0.50 grid breakpoints for naive mean and Yuma are a coarse-grid artifact (naive leaks linearly and crosses near 48% attacker stake; Yuma stays flat, then falls off the cliff) — instead of letting users misread them as equal robustness.
- A similarly named project ("YumaLab") already exists on HackQuest; this project is **Yuma AttackLab**, built around adversarial scenario testing and the kappa / 1 − kappa two-threshold analysis. We make no claims about the other project's feature set.

## Go-to-market

The users are subnet designers and validator operators preparing a launch or a mechanism change. The wedge is free and open-source (MIT): clone, run one command, get a breakpoint report you can attach to a subnet proposal or a governance discussion. Adoption path: (1) hackathon release with dashboard + report; (2) scenario packs contributed per subnet archetype (inference, storage, data, prediction) with quality distributions matched to each commodity; (3) CI integration — a GitHub Action that fails a pull request when a mechanism change moves a breakpoint the wrong way; (4) optional hosted sweeps for large parameter grids. The tool stays offline-first; hosted compute is an upsell, never a requirement. No revenue or user numbers are claimed today — this is a prototype seeking its first subnet teams.

## Roadmap

- **Now (hackathon):** six scenarios, four mechanisms, breakpoint sweep, slider dashboard, multi-seed + subnet-scale stability checks, 16 unit tests including known-answer consensus and cliff tests.
- **Next:** kappa × stake heatmap export, validator-count (Sybil UID) sweep for stake-blind mechanisms, commit-reveal and bond-EMA approximations, per-archetype scenario packs.
- **Later:** import a real subnet's weight matrix and replay it against counterfactual attacker stake; CI gate; hosted large-grid sweeps.

## Run it

Requires Python 3.10+. No pip install, no API keys, no network.

```bash
python3 -m yuma_attacklab run --scenario all   # JSON + HTML report
python3 -m yuma_attacklab dashboard            # interactive slider dashboard
python3 -m yuma_attacklab run --scenario all --miners 256 --validators 64
python3 -m unittest discover -s tests -v       # 16 tests
```

## Disclosure

All code and documentation were newly written during the 2026 Bittensor Global Hackathon. The simulator implements a **simplified, single-step model** of Yuma Consensus (stake-weighted kappa-median consensus, upward clipping, sigmoid trust). It is **not** an exact Bittensor chain implementation and omits bond EMA, liquid alpha, commit-reveal weights, immunity periods, and subtensor fixed-point arithmetic. Findings are properties of this model under the stated population parameters (20 miners, 12 validators, seeded quality/noise distributions), verified across five seeds — they are design guidance, not measurements of any live subnet. Validator trust is a diagnostic only and is not comparable across mechanisms, because each mechanism defines validator agreement differently.

**License:** MIT. **Author:** AKAS.
