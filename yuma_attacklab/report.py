"""Self-contained static HTML + inline SVG report generator for Yuma AttackLab.

Produces a zero-external-resource HTML file with inline CSS and inline SVG charts.
"""

from __future__ import annotations

import html
from typing import Any

from .sim import MECHANISMS

MECHANISM_COLORS = {
    "naive_stake_weighted_mean": "#dc2626",  # red
    "yuma_kappa_clip": "#2563eb",            # blue
    "plain_median": "#059669",               # green
    "trimmed_mean": "#d97706",               # amber
}

MECHANISM_LABELS = {
    "naive_stake_weighted_mean": "Naive Stake-Weighted Mean",
    "yuma_kappa_clip": "Yuma Kappa Clip",
    "plain_median": "Plain Median",
    "trimmed_mean": "Trimmed Mean",
}


def _fmt_float(val: float | None, digits: int = 4) -> str:
    if val is None:
        return "n/a"
    return f"{val:.{digits}f}"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "n/a"
    return f"{val * 100.0:.1f}%"


def _build_breakpoint_svg(sweep: dict[str, Any], kappa: float) -> str:
    """Build an inline SVG line chart for the collusion_ring breakpoint sweep."""
    width = 760
    height = 380
    pad_left = 68
    pad_right = 28
    pad_top = 28
    pad_bottom = 58
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    steps = sweep["steps"]
    shares = [s["attacker_stake_share"] for s in steps]
    x_min = min(shares) if shares else 0.0
    x_max = max(shares) if shares else 0.8
    if x_max <= x_min:
        x_max = x_min + 1.0

    def sx(x: float) -> float:
        return pad_left + ((x - x_min) / (x_max - x_min)) * plot_w

    def sy(y: float) -> float:
        return pad_top + (1.0 - max(0.0, min(1.0, y))) * plot_h

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="Collusion ring breakpoint chart">'
    ]

    # Plot background
    parts.append(
        f'<rect x="{pad_left}" y="{pad_top}" width="{plot_w}" height="{plot_h}" '
        f'fill="#ffffff" stroke="#cbd5e1" stroke-width="1"/>'
    )

    # Horizontal gridlines and Y-axis ticks (0.0 to 1.0)
    for i in range(6):
        yv = i * 0.2
        py = sy(yv)
        parts.append(
            f'<line x1="{pad_left}" y1="{py:.1f}" x2="{pad_left + plot_w}" y2="{py:.1f}" '
            f'stroke="#e2e8f0" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_left - 10}" y="{py + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#475569">{yv:.1f}</text>'
        )

    # Vertical gridlines and X-axis ticks
    x_ticks = [round(v * 0.1, 1) for v in range(int(round(x_max * 10)) + 1)]
    for xv in x_ticks:
        if xv < x_min - 1e-9 or xv > x_max + 1e-9:
            continue
        px = sx(xv)
        parts.append(
            f'<line x1="{px:.1f}" y1="{pad_top}" x2="{px:.1f}" y2="{pad_top + plot_h}" '
            f'stroke="#e2e8f0" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{px:.1f}" y="{pad_top + plot_h + 18}" text-anchor="middle" '
            f'font-size="11" fill="#475569">{xv:.1f}</text>'
        )

    # Breakpoint threshold line (y = 0.5)
    y_thresh = sy(0.5)
    parts.append(
        f'<line x1="{pad_left}" y1="{y_thresh:.1f}" x2="{pad_left + plot_w}" y2="{y_thresh:.1f}" '
        f'stroke="#64748b" stroke-width="1.5" stroke-dasharray="6,4"/>'
    )
    parts.append(
        f'<text x="{pad_left + 8}" y="{y_thresh - 6:.1f}" font-size="11" '
        f'font-weight="600" fill="#475569">Breakpoint threshold (honest share = 0.50)</text>'
    )

    # Kappa reference line
    if x_min <= kappa <= x_max:
        x_kap = sx(kappa)
        parts.append(
            f'<line x1="{x_kap:.1f}" y1="{pad_top}" x2="{x_kap:.1f}" y2="{pad_top + plot_h}" '
            f'stroke="#94a3b8" stroke-width="1.2" stroke-dasharray="3,4"/>'
        )
        parts.append(
            f'<text x="{x_kap + 6:.1f}" y="{pad_top + 14}" font-size="11" '
            f'fill="#64748b">kappa = {kappa:.2f}</text>'
        )

    # Mechanism polylines and markers
    for mech in MECHANISMS:
        color = MECHANISM_COLORS[mech]
        coords = [
            (sx(step["attacker_stake_share"]), sy(step["mechanisms"][mech]["honest_reward_share"]))
            for step in steps
        ]
        point_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
        parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{point_str}"/>'
        )
        for x, y in coords:
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{color}" stroke="#ffffff" stroke-width="1"/>'
            )

    # Axis labels
    parts.append(
        f'<text x="{pad_left + plot_w / 2:.1f}" y="{height - 14}" text-anchor="middle" '
        f'font-size="12" font-weight="600" fill="#1e293b">Attacker Stake Share (collusion_ring)</text>'
    )
    parts.append(
        f'<text x="18" y="{pad_top + plot_h / 2:.1f}" text-anchor="middle" '
        f'font-size="12" font-weight="600" fill="#1e293b" '
        f'transform="rotate(-90 18 {pad_top + plot_h / 2:.1f})">Honest Miner Reward Share</text>'
    )

    parts.append("</svg>")
    return "\n".join(parts)


def render_html_report(results: dict[str, Any]) -> str:
    """Render a complete, zero-external-resource HTML report from simulation results."""
    meta = results["meta"]
    scenarios = results["scenarios"]
    sweep = results["collusion_sweep"]
    breakpoints = sweep["breakpoints"]

    svg_chart = _build_breakpoint_svg(sweep, meta["kappa"])

    # Legend HTML
    legend_items: list[str] = []
    for mech in MECHANISMS:
        color = MECHANISM_COLORS[mech]
        label = html.escape(MECHANISM_LABELS[mech])
        bp = breakpoints[mech]
        bp_text = f"breakpoint @ {bp:.2f}" if bp is not None else "no breakpoint up to 0.80"
        legend_items.append(
            f'<div class="legend-item">'
            f'<span class="swatch" style="background:{color}"></span>'
            f'<span><strong>{label}</strong> ({html.escape(bp_text)})</span>'
            f'</div>'
        )
    legend_html = "\n".join(legend_items)

    # Scenario x mechanism table rows
    table_rows: list[str] = []
    for scen_name, scen_data in scenarios.items():
        mechs = scen_data["mechanisms"]
        att_stake = scen_data["attacker_stake_share"]
        for idx, mech in enumerate(MECHANISMS):
            m = mechs[mech]
            vt = m["validator_trust"]
            row_cls = "group-start" if idx == 0 else ""
            scen_cell = (
                f'<td rowspan="{len(MECHANISMS)}" class="scen-cell">'
                f'<div class="scen-name">{html.escape(scen_name)}</div>'
                f'<div class="scen-sub">attacker stake: {_fmt_pct(att_stake)} '
                f'| att miners: {scen_data["num_attacker_miners"]}</div>'
                f'</td>'
                if idx == 0
                else ""
            )
            color = MECHANISM_COLORS[mech]
            has_att_miners = scen_data["num_attacker_miners"] > 0
            att_share = m["attacker_reward_share"] if has_att_miners else None
            att_roi = m["attacker_roi"] if has_att_miners else None
            table_rows.append(
                f'<tr class="{row_cls}">'
                f"{scen_cell}"
                f'<td><span class="dot" style="background:{color}"></span>'
                f'{html.escape(mech)}</td>'
                f'<td class="num">{_fmt_float(m["honest_reward_share"])}</td>'
                f'<td class="num">{_fmt_float(att_share)}</td>'
                f'<td class="num">{_fmt_float(att_roi, 3)}</td>'
                f'<td class="num">{_fmt_float(m["spearman_rank_correlation"], 4)}</td>'
                f'<td class="num">{_fmt_float(m["gini_coefficient"], 4)}</td>'
                f'<td class="num">{_fmt_float(vt["honest_mean"], 4)}</td>'
                f'<td class="num">{_fmt_float(vt["attacker_mean"], 4)}</td>'
                f"</tr>"
            )
    rows_html = "\n".join(table_rows)

    # Sweep table rows
    sweep_rows: list[str] = []
    for step in sweep["steps"]:
        share = step["attacker_stake_share"]
        cells = "".join(
            f'<td class="num">{_fmt_float(step["mechanisms"][mech]["honest_reward_share"], 4)}</td>'
            for mech in MECHANISMS
        )
        sweep_rows.append(f'<tr><td class="num">{share:.2f}</td>{cells}</tr>')
    sweep_rows_html = "\n".join(sweep_rows)


    # --- QC caveats with numbers taken from this run's own results ---
    def _mech(scen, mech):
        return scenarios.get(scen, {}).get("mechanisms", {}).get(mech, {})

    whale_yuma = _mech("stake_whale", "yuma_kappa_clip")
    whale_naive = _mech("stake_whale", "naive_stake_weighted_mean")
    copy_yuma = _mech("weight_copying", "yuma_kappa_clip")
    copy_trust = copy_yuma.get("validator_trust", {}).get("attacker_mean")
    honest_trust = copy_yuma.get("validator_trust", {}).get("honest_mean")
    coll_trimmed = _mech("collusion_ring", "trimmed_mean")
    steps_by_share = {round(st["attacker_stake_share"], 2): st for st in sweep["steps"]}

    def _honest_at(share, mech="yuma_kappa_clip"):
        step = steps_by_share.get(share)
        if step is None:
            return "n/a"
        return _fmt_float(step["mechanisms"][mech]["honest_reward_share"])

    caveats_html = f"""
  <section class="card">
    <h2>How to Read These Results (Caveats)</h2>
    <ul class="caveats">
      <li><strong>The kappa cliff / whale capture is the mechanism, not a bug.</strong>
      Yuma kappa-clip holds honest share near-flat while attacker stake stays below
      kappa, then collapses: in this sweep honest share is {_honest_at(0.45)} at 45%
      attacker stake, {_honest_at(0.50)} at exactly 50% (kappa), and 0.0000 just past
      kappa. In the stake_whale scenario (55% stake, above kappa) honest share under
      Yuma kappa-clip is {_fmt_float(whale_yuma.get("honest_reward_share"))} while naive
      mean still leaves {_fmt_float(whale_naive.get("honest_reward_share"))}. A stake
      majority <em>is</em> the consensus &mdash; kappa-majority capture. In general there are
      two thresholds: attacker weights reach consensus at attacker stake = kappa, honest
      miners lose consensus past 1&minus;kappa; they coincide only at kappa 0.50 (see the
      dashboard kappa slider for the kappa &ne; 0.50 regimes).</li>
      <li><strong>Identical 0.50 breakpoints are a grid artifact.</strong> The sweep uses a
      coarse 0.05 stake grid. Naive mean leaks roughly linearly from the first percent and
      crosses honest share 0.50 near 48% attacker stake; Yuma kappa-clip stays flat, then
      falls off the kappa cliff. Equal grid breakpoints do not mean equal robustness.</li>
      <li><strong>Median / trimmed mean are stake-blind.</strong> Their flat sweep lines only
      reflect the fixed attacker validator count (4 of 12). "No breakpoint up to 0.80" is
      not "safe": they are exposed to validator-count (Sybil UID) attacks instead, and
      trimmed mean leaks a constant {_fmt_float(coll_trimmed.get("attacker_reward_share"))}
      attacker share in collusion_ring at any positive stake. Note the stake-0
      discontinuity: at exactly 0% the attacker validators do not exist yet, so count-based
      mechanisms step between 0% and the first positive stake &mdash; scenario construction,
      not a mechanism effect.</li>
      <li><strong>Weight-copying has no attacker miners</strong>, so attacker share / ROI are
      shown as n/a. The detection signal is trust: copying validators score the
      <em>highest</em> mean trust under Yuma kappa-clip ({_fmt_float(copy_trust)} vs honest
      {_fmt_float(honest_trust)}) because copied weights agree with consensus by construction.
      High trust alone cannot distinguish copying from honest scoring.</li>
      <li><strong>Trust is a diagnostic, not a cross-mechanism score.</strong> Trust uses a
      different agreement definition per mechanism (clipped-weight survival for Yuma,
      overlap with rewards elsewhere), so trust values are not comparable across mechanisms.</li>
      <li><strong>Single-seed caveat.</strong> This report is one seed ({meta["seed"]}). Seeds
      1, 7, 42, 123, 999 reproduce the same conclusions (collusion attacker share naive
      ~0.37 vs Yuma ~0.05&ndash;0.07; whale honest share 0.0000 under Yuma in every seed);
      see the README multi-seed table.</li>
    </ul>
  </section>
"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yuma AttackLab Report</title>
<style>
  :root {{
    --bg: #f8fafc;
    --card: #ffffff;
    --text: #0f172a;
    --muted: #475569;
    --border: #e2e8f0;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5;
  }}
  .container {{
    max-width: 1120px;
    margin: 0 auto;
  }}
  header {{
    margin-bottom: 24px;
  }}
  h1 {{
    margin: 0 0 6px 0;
    font-size: 26px;
    letter-spacing: -0.02em;
  }}
  h2 {{
    margin: 0 0 12px 0;
    font-size: 18px;
  }}
  .subtitle {{
    color: var(--muted);
    font-size: 14px;
    margin: 0;
  }}
  .meta-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    margin-top: 12px;
  }}
  .pill {{
    background: #e2e8f0;
    color: #1e293b;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 20px;
    margin-bottom: 24px;
  }}
  .chart-wrap {{
    overflow-x: auto;
  }}
  .legend {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px 24px;
    margin-top: 12px;
    font-size: 13px;
  }}
  .legend-item {{
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  .swatch {{
    width: 14px;
    height: 4px;
    border-radius: 2px;
    display: inline-block;
  }}
  .dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    display: inline-block;
    margin-right: 6px;
    vertical-align: middle;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  th, td {{
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
    text-align: left;
  }}
  th {{
    background: #f1f5f9;
    font-weight: 600;
    color: #334155;
    white-space: nowrap;
  }}
  td.num, th.num {{
    text-align: right;
    font-variant-numeric: tabular-nums;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  tr.group-start td {{
    border-top: 2px solid #cbd5e1;
  }}
  .scen-cell {{
    vertical-align: top;
    background: #f8fafc;
  }}
  .scen-name {{
    font-weight: 700;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  .scen-sub {{
    font-size: 11px;
    color: var(--muted);
    margin-top: 2px;
  }}
  .table-wrap {{
    overflow-x: auto;
  }}
  .caveats li {{
    margin-bottom: 8px;
    font-size: 14px;
  }}
  footer {{
    font-size: 12px;
    color: var(--muted);
    margin-top: 12px;
  }}
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>Yuma AttackLab &mdash; Incentive Stress-Test Report</h1>
    <p class="subtitle">Simplified, deterministic Yuma Consensus attack simulator (not an exact Bittensor chain implementation).</p>
    <div class="meta-bar">
      <span class="pill">Seed: {meta["seed"]}</span>
      <span class="pill">Kappa: {meta["kappa"]:.2f}</span>
      <span class="pill">Miners: {meta["num_miners"]}</span>
      <span class="pill">Validators: {meta["num_validators"]}</span>
      <span class="pill">Trust beta: {meta["trust_beta"]:.1f}</span>
    </div>
  </header>

  <section class="card">
    <h2>Collusion Ring Breakpoint Sweep</h2>
    <p class="subtitle" style="margin-bottom: 12px;">
      Honest miner reward share vs. attacker validator stake share (0.00 to 0.80). Breakpoint is the first stake share where honest reward share drops below 0.50.
    </p>
    <div class="chart-wrap">
      {svg_chart}
    </div>
    <div class="legend">
      {legend_html}
    </div>
  </section>

  <section class="card">
    <h2>Scenario &times; Mechanism Metrics</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Scenario</th>
            <th>Mechanism</th>
            <th class="num">Honest Share</th>
            <th class="num">Attacker Share</th>
            <th class="num">Attacker ROI</th>
            <th class="num">Spearman r</th>
            <th class="num">Gini</th>
            <th class="num">Honest Trust</th>
            <th class="num">Attacker Trust</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>
    </div>
  </section>

  {caveats_html}

  <section class="card">
    <h2>Collusion Sweep Values (Honest Reward Share)</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th class="num">Attacker Stake</th>
            <th class="num">naive_stake_weighted_mean</th>
            <th class="num">yuma_kappa_clip</th>
            <th class="num">plain_median</th>
            <th class="num">trimmed_mean</th>
          </tr>
        </thead>
        <tbody>
          {sweep_rows_html}
        </tbody>
      </table>
    </div>
  </section>

  <footer>
    Generated by yuma_attacklab v{html.escape(meta["version"])}. Self-contained static HTML with zero external resources.
  </footer>
</div>
</body>
</html>
"""
