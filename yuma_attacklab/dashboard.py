"""Interactive slider dashboard generator for Yuma AttackLab.

Builds one self-contained dashboard.html (zero external resources). Every data
point embedded in the page is computed here by the same Python simulation in
sim.py (seed 42 by default) — the browser only renders precomputed sweeps,
it never invents numbers.
"""

from __future__ import annotations

import json
from typing import Any

from .sim import DEFAULT_SEED, MECHANISMS, build_scenario, evaluate_mechanism

def _epoch_chart_svg(seed: int = DEFAULT_SEED) -> str:
    """Precomputed collusion-ramp epoch chart (v4): honest vs attacker dividend."""
    from .epochs import run_epoch_scenario
    run = run_epoch_scenario('collusion_ramp', seed=seed)
    series = run['series']; cap = run['time_to_capture_epoch']
    W,H,L,R,T,B = 1000,360,70,24,26,48
    def X(e): return L + (e-1)/max(1,len(series)-1)*(W-L-R)
    def Y(v): return T + (1-v)*(H-T-B)
    def pts(key): return ' '.join(f'{X(r["epoch"]):.1f},{Y(r[key]):.1f}' for r in series)
    grid = ''.join(f'<line x1="{L}" y1="{Y(v):.0f}" x2="{W-R}" y2="{Y(v):.0f}" stroke="#232c5c"/>'
                   f'<text x="{L-10}" y="{Y(v)+4:.0f}" fill="#a7b0d8" font-size="13" text-anchor="end">{v:.1f}</text>'
                   for v in (0,.25,.5,.75,1.0))
    capline = ''
    if cap:
        capline = (f'<line x1="{X(cap):.0f}" y1="{T}" x2="{X(cap):.0f}" y2="{H-B}" stroke="#e3b341" stroke-dasharray="4 4"/>'
                   f'<text x="{X(cap)+8:.0f}" y="{T+16}" fill="#e3b341" font-size="14">capture epoch {cap}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Epoch chart: honest reward share and attacker dividend share over 100 epochs">'
            f'{grid}{capline}'
            f'<polyline fill="none" stroke="#60a5fa" stroke-width="2.6" points="{pts("honest_reward_share")}"/>'
            f'<polyline fill="none" stroke="#f87171" stroke-width="2.6" points="{pts("attacker_dividend_share")}"/>'
            f'<text x="{(L+W-R)//2}" y="{H-12}" fill="#eef1ff" font-size="13" text-anchor="middle">Epoch (tempo) — collusion stake ramps 10% to 60%</text></svg>')


DASHBOARD_SCENARIOS = ("collusion_ring", "sybil_swarm", "stake_whale")
KAPPA_GRID = [round(0.30 + 0.05 * i, 2) for i in range(9)]  # 0.30 .. 0.70
STAKE_GRID = [round(0.01 * i, 2) for i in range(81)]  # 0.00 .. 0.80


def build_dashboard_data(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Sweep attacker stake x kappa x scenario; honest reward share per mechanism."""
    data: dict[str, Any] = {
        "seed": seed,
        "kappa_grid": KAPPA_GRID,
        "stake_grid": STAKE_GRID,
        "mechanisms": list(MECHANISMS),
        "scenarios": {},
    }
    for scenario in DASHBOARD_SCENARIOS:
        per_kappa: dict[str, dict[str, list[float]]] = {}
        for kappa in KAPPA_GRID:
            series: dict[str, list[float]] = {mech: [] for mech in MECHANISMS}
            for share in STAKE_GRID:
                instance = build_scenario(
                    scenario, seed=seed, attacker_stake_share=share
                )
                for mech in MECHANISMS:
                    metrics = evaluate_mechanism(instance, mech, kappa=kappa)
                    series[mech].append(round(metrics["honest_reward_share"], 4))
            per_kappa[f"{kappa:.2f}"] = series
        data["scenarios"][scenario] = per_kappa
    return data


def render_dashboard_html(seed: int = DEFAULT_SEED) -> str:
    """Render dashboard.html with embedded sweep data from build_dashboard_data."""
    data = build_dashboard_data(seed=seed)
    data_json = json.dumps(data, separators=(",", ":"))
    coll = data["scenarios"]["collusion_ring"]["0.50"]
    html_doc = _TEMPLATE.replace("__DATA_JSON__", data_json)
    html_doc = html_doc.replace("__SEED__", str(seed))
    html_doc = html_doc.replace("__EPOCH_CHART__", _epoch_chart_svg(seed))
    html_doc = html_doc.replace("__CLIFF45__", f"{coll['yuma_kappa_clip'][45]:.4f}")
    html_doc = html_doc.replace("__CLIFF50__", f"{coll['yuma_kappa_clip'][50]:.4f}")
    html_doc = html_doc.replace(
        "__TRIMLEAK__", f"{(1.0 - coll['trimmed_mean'][35]) * 100:.1f}"
    )
    return html_doc


_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yuma AttackLab — Incentive Attack Dashboard</title>
<style>
  :root{--bg:#0d1226;--card:#161d3d;--ink:#eef1ff;--muted:#a7b0d8;--gold:#e3b341;--line:#2a3468}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;line-height:1.5}
  .batik{height:14px;background:
    radial-gradient(circle at 10px 7px,transparent 5px,var(--gold) 5px,var(--gold) 6px,transparent 7px),
    radial-gradient(circle at 30px 7px,transparent 5px,#7c5cd6 5px,#7c5cd6 6px,transparent 7px);
    background-size:40px 14px;opacity:.85}
  .wrap{max-width:1080px;margin:0 auto;padding:22px 18px 34px}
  h1{margin:4px 0 4px;font-size:27px;letter-spacing:-.02em}
  h1 .gold{color:var(--gold)}
  .sub{color:var(--muted);margin:0 0 16px;max-width:820px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:16px}
  .controls{display:grid;grid-template-columns:1fr 1fr;gap:18px}
  @media(max-width:720px){.controls{grid-template-columns:1fr}}
  label{font-weight:700;font-size:14px;display:flex;justify-content:space-between}
  label output{color:var(--gold);font-variant-numeric:tabular-nums}
  input[type=range]{width:100%;accent-color:var(--gold);height:28px}
  .hint{color:var(--muted);font-size:12px;margin-top:2px}
  .scenarios{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px}
  .scenarios button{background:#0d1226;color:var(--ink);border:1px solid var(--line);
    border-radius:999px;padding:7px 14px;font-size:13px;font-weight:700;cursor:pointer}
  .scenarios button.active{background:var(--gold);color:#1a1405;border-color:var(--gold)}
  canvas{width:100%;height:auto;display:block;background:#0a0f22;border-radius:8px}
  .legend{display:flex;flex-wrap:wrap;gap:8px 20px;font-size:13px;margin-top:10px}
  .sw{display:inline-block;width:16px;height:4px;border-radius:2px;vertical-align:middle;margin-right:6px}
  table{width:100%;border-collapse:collapse;font-size:14px}
  th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left}
  td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;
    font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
  .alert{border-left:4px solid var(--gold);background:#1d2549;padding:12px 14px;border-radius:0 8px 8px 0;margin-top:14px}
  .caveat{color:var(--muted);font-size:13px}
  .caveat li{margin-bottom:5px}
  footer{color:var(--muted);font-size:12px}
</style>
</head>
<body>
<div class="batik" aria-hidden="true"></div>
<div class="wrap">
  <h1>Yuma <span class="gold">AttackLab</span> — Incentive Attack Dashboard</h1>
  <p class="sub">How much attacker stake does it take to steal honest miners' rewards?
  Drag the sliders. Every point on this chart was precomputed by the same Python
  simulation that ships in this repo (seed __SEED__, 20 miners, 12 validators) —
  the browser only renders it.</p>

  <section class="card">
    <div class="scenarios" id="scenarios" role="group" aria-label="Scenario">
      <button data-s="collusion_ring" class="active">Collusion ring</button>
      <button data-s="sybil_swarm">Sybil swarm</button>
      <button data-s="stake_whale">Stake whale</button>
    </div>
    <div class="controls">
      <div>
        <label for="stake">Attacker stake share <output id="stakeOut">35%</output></label>
        <input type="range" id="stake" min="0" max="80" step="1" value="35">
        <div class="hint">Share of total validator stake controlled by the attacker (0–80%).</div>
      </div>
      <div>
        <label for="kappa">Kappa (consensus threshold) <output id="kappaOut">0.50</output></label>
        <input type="range" id="kappa" min="30" max="70" step="5" value="50">
        <div class="hint">Nearest precomputed grid point (0.30–0.70 in 0.05 steps). Bittensor default is 0.50.</div>
      </div>
    </div>
  </section>

  <section class="card">
    <canvas id="chart" width="1000" height="520" role="img"
      aria-label="Honest miner reward share versus attacker stake share, four mechanisms"></canvas>
    <div class="legend" id="legend"></div>
    <div class="alert" id="alert"></div>
  </section>

  <section class="card">
    <h2 style="margin:0 0 10px;font-size:17px">Readout at the slider point</h2>
    <table>
      <thead><tr><th>Mechanism</th><th class="num">Honest share</th>
      <th class="num">Attacker share</th><th>Reading</th></tr></thead>
      <tbody id="readout"></tbody>
    </table>
  </section>

  <section class="card">
    <h2 style="margin:0 0 6px;font-size:17px">Multi-epoch: the capture cliff in time (v4)</h2>
    <p class="caveat" style="margin:0 0 10px">Collusion stake ramps 10% to 60% over 100 epochs
    (bond EMA alpha 0.1, seed __SEED__). <span style="color:#60a5fa">Honest reward share</span> holds
    near 0.88 until attacker stake crosses 1&minus;kappa, then falls to 0 in one epoch;
    <span style="color:#f87171">attacker dividend share</span> jumps the same epoch and keeps
    compounding through bonds. Precomputed by <code>python3 -m yuma_attacklab epochs</code> —
    commit-reveal delay does not move the capture epoch, and immunity pruning only helps while
    newcomers are honest (see README v4 findings).</p>
    __EPOCH_CHART__
  </section>

  <section class="card caveat">
    <h2 style="margin:0 0 8px;font-size:16px;color:var(--ink)">How to read this — and what it does not prove</h2>
    <ul>
      <li><strong>The kappa cliff is the mechanism, not a bug.</strong> Yuma kappa-clip holds
      honest share near-flat while attacker stake stays below kappa, then collapses: at
      kappa 0.50 honest share is __CLIFF45__ at 45% attacker stake, __CLIFF50__ at exactly 50%, and
      0.0000 at 51% (seed __SEED__). A stake majority <em>is</em> the consensus — that is kappa-majority capture.</li>
      <li><strong>Two thresholds, not one.</strong> Attacker weights reach consensus once
      attacker stake reaches kappa; honest miners lose consensus once attacker stake passes
      1&minus;kappa (honest validators no longer hold kappa). At the default kappa 0.50 both
      coincide, giving the single cliff. Below 0.50 the fall is gradual between kappa and
      1&minus;kappa; above 0.50 honest share collapses to zero well before the attacker holds
      a stake majority. Try kappa 0.30 and 0.70.</li>
      <li><strong>Naive mean leaks linearly from the first percent</strong> and crosses honest
      share 0.50 near 48% attacker stake; the identical 0.50 "breakpoints" in coarse 0.05-grid
      tables are a grid artifact, not equal robustness.</li>
      <li><strong>Median / trimmed mean ignore stake entirely</strong> — flat lines here only mean
      the attacker validator <em>count</em> is fixed (4 of 12). "No breakpoint" is not "safe":
      they are exposed to validator-count (Sybil UID) attacks instead, and trimmed mean leaks a
      constant ~__TRIMLEAK__% to colluders at any positive stake.</li>
      <li><strong>Stake-0 discontinuity:</strong> at exactly 0% the attacker validators do not
      exist yet, so count-based mechanisms jump between 0% and 1%. That step is scenario
      construction, not a mechanism effect.</li>
      <li>Single seed (__SEED__) shown; seeds 1, 7, 42, 123, 999 give the same conclusions
      (see README multi-seed table). Simplified single-step Yuma model — not the exact
      Bittensor chain implementation. Validator trust scores are diagnostics only and are
      not comparable across mechanisms.</li>
    </ul>
  </section>
  <footer>Generated by <code>python3 -m yuma_attacklab dashboard</code> · self-contained, zero external resources · author AKAS</footer>
</div>
<script>
const DATA = __DATA_JSON__;
const LABELS = {naive_stake_weighted_mean:"Naive stake-weighted mean",yuma_kappa_clip:"Yuma kappa-clip",
  plain_median:"Plain median (stake-blind)",trimmed_mean:"Trimmed mean (stake-blind)"};
const COLORS = {naive_stake_weighted_mean:"#f87171",yuma_kappa_clip:"#60a5fa",
  plain_median:"#34d399",trimmed_mean:"#fbbf24"};
let scenario = "collusion_ring";
const $ = id => document.getElementById(id);
$("legend").innerHTML = DATA.mechanisms.map(m =>
  `<span><span class="sw" style="background:${COLORS[m]}"></span>${LABELS[m]}</span>`).join("");
document.querySelectorAll("#scenarios button").forEach(b => b.onclick = () => {
  document.querySelectorAll("#scenarios button").forEach(x => x.classList.remove("active"));
  b.classList.add("active"); scenario = b.dataset.s; draw();
});
$("stake").oninput = draw; $("kappa").oninput = draw;

function draw(){
  const stakePct = +$("stake").value, kappa = (+$("kappa").value/100).toFixed(2);
  $("stakeOut").textContent = stakePct + "%"; $("kappaOut").textContent = kappa;
  const series = DATA.scenarios[scenario][kappa];
  const cv = $("chart"), ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height, L = 70, R = 24, T = 26, B = 56;
  const X = v => L + (v/0.8)*(W-L-R), Y = v => T + (1-v)*(H-T-B);
  ctx.clearRect(0,0,W,H); ctx.font = "13px sans-serif";
  for(let i=0;i<=5;i++){ const yv=i*0.2;
    ctx.strokeStyle="#232c5c"; ctx.beginPath(); ctx.moveTo(L,Y(yv)); ctx.lineTo(W-R,Y(yv)); ctx.stroke();
    ctx.fillStyle="#a7b0d8"; ctx.textAlign="right"; ctx.fillText(yv.toFixed(1),L-10,Y(yv)+4); }
  for(let i=0;i<=8;i++){ const xv=i*0.1;
    ctx.fillStyle="#a7b0d8"; ctx.textAlign="center"; ctx.fillText(xv.toFixed(1),X(xv),H-B+22); }
  ctx.strokeStyle="#8b93b8"; ctx.setLineDash([6,4]);
  ctx.beginPath(); ctx.moveTo(L,Y(0.5)); ctx.lineTo(W-R,Y(0.5)); ctx.stroke();
  ctx.fillStyle="#c6cdea"; ctx.textAlign="left";
  ctx.fillText("honest share = 0.50",L+8,Y(0.5)-8);
  const kx = X(+kappa);
  ctx.strokeStyle="#e3b341"; ctx.setLineDash([3,4]);
  ctx.beginPath(); ctx.moveTo(kx,T); ctx.lineTo(kx,H-B); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle="#e3b341"; ctx.fillText("kappa = "+kappa,kx+6,T+14);
  const collapse = 1 - (+kappa);
  if(Math.abs(collapse - (+kappa)) > 0.001 && collapse <= 0.8){
    const cx = X(collapse);
    ctx.strokeStyle="#f87171"; ctx.setLineDash([3,4]);
    ctx.beginPath(); ctx.moveTo(cx,T); ctx.lineTo(cx,H-B); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle="#f87171"; ctx.fillText("1-kappa = "+collapse.toFixed(2),cx+6,T+32);
    ctx.fillText("honest consensus lost →",cx+6,T+50);
  } else {
    ctx.fillText("kappa cliff →",kx+6,T+32);
  }
  for(const m of DATA.mechanisms){
    ctx.strokeStyle=COLORS[m]; ctx.lineWidth=2.6; ctx.beginPath();
    series[m].forEach((v,i)=>{ const x=X(DATA.stake_grid[i]),y=Y(v);
      i?ctx.lineTo(x,y):ctx.moveTo(x,y); });
    ctx.stroke();
    const v=series[m][stakePct];
    ctx.fillStyle=COLORS[m]; ctx.beginPath(); ctx.arc(X(stakePct/100),Y(v),5,0,7); ctx.fill();
    ctx.strokeStyle="#0a0f22"; ctx.lineWidth=1.5; ctx.stroke();
  }
  ctx.strokeStyle="#eef1ff"; ctx.lineWidth=1;
  ctx.beginPath(); ctx.moveTo(X(stakePct/100),T); ctx.lineTo(X(stakePct/100),H-B); ctx.stroke();
  ctx.fillStyle="#eef1ff"; ctx.textAlign="center";
  ctx.fillText("Attacker stake share",(L+W-R)/2,H-14);
  ctx.save(); ctx.translate(20,(T+H-B)/2); ctx.rotate(-Math.PI/2);
  ctx.fillText("Honest miner reward share",0,0); ctx.restore();

  const notes = {naive_stake_weighted_mean:"leaks linearly with stake",
    yuma_kappa_clip:"flat below kappa, cliff at kappa",
    plain_median:"stake-blind: count attack surface",
    trimmed_mean: scenario==="collusion_ring" ? "stake-blind: constant leak"
      : "stake-blind: count-driven"};
  $("readout").innerHTML = DATA.mechanisms.map(m=>{
    const h=series[m][stakePct];
    return `<tr><td><span class="sw" style="background:${COLORS[m]}"></span>${LABELS[m]}</td>`+
      `<td class="num">${h.toFixed(4)}</td><td class="num">${(1-h).toFixed(4)}</td><td>${notes[m]}</td></tr>`;
  }).join("");
  const yuma = series.yuma_kappa_clip[stakePct], naive = series.naive_stake_weighted_mean[stakePct];
  const share = stakePct/100, kap = +kappa, collapseT = 1 - kap;
  let msg;
  if(yuma < 0.01)
    msg = `<strong>Honest consensus lost:</strong> at ${stakePct}% attacker stake with kappa ${kappa}, `+
      `honest validators hold ${(100-stakePct)}% of stake, below the ${Math.round(kap*100)}% needed for `+
      `honest miners to reach consensus (collapse threshold 1-kappa = ${collapseT.toFixed(2)}), so honest `+
      `share under Yuma kappa-clip is ${yuma.toFixed(4)}. `+
      (kap > 0.5 ? `Note the attacker does not even hold a stake majority — a high kappa makes honest `+
        `consensus fragile. ` : `The attacker's weights are the consensus — kappa-majority capture. `)+
      `Naive mean still leaves honest miners ${naive.toFixed(4)}.`;
  else if(share >= kap && kap < 0.5)
    msg = `<strong>Attacker weights reach consensus, honest consensus survives:</strong> attacker stake `+
      `${stakePct}% has passed kappa ${kappa}, so attacker-boosted miners enter consensus and honest share `+
      `under Yuma kappa-clip degrades to ${yuma.toFixed(4)} — but honest validators still hold kappa until `+
      `attacker stake passes 1-kappa = ${collapseT.toFixed(2)}, where honest share collapses to zero. `+
      `Naive mean is at ${naive.toFixed(4)}.`;
  else if(share >= kap)
    msg = `<strong>At the kappa cliff:</strong> attacker stake ${stakePct}% has reached kappa ${kappa}. `+
      `Honest share under Yuma kappa-clip is ${yuma.toFixed(4)} and collapses to zero just past `+
      `1-kappa = ${collapseT.toFixed(2)}.`;
  else
    msg = `<strong>Below both thresholds:</strong> at ${stakePct}% attacker stake (kappa ${kappa}), attacker `+
      `weights have not reached consensus and honest validators still hold it, so Yuma kappa-clip keeps `+
      `honest share at ${yuma.toFixed(4)} while naive mean has already leaked to ${naive.toFixed(4)}. `+
      `Drag stake upward to cross kappa, then 1-kappa.`;
  $("alert").innerHTML = msg;
}
draw();
</script>
</body>
</html>
"""
