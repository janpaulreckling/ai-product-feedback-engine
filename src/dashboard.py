"""Single-file, zero-dependency HTML dashboard (charts embedded as base64, vanilla JS, no network calls)."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Dict, List

FIELDS = ["issue_tag", "category", "product_area", "impact_type", "affected_users", "arr_impact_usd",
          "weighted_arr_usd", "churned_arr_usd", "exposed_arr_usd", "retention_delta", "retention_drop"]


def _b64(path: Path) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode()


def _json_for_script(obj) -> str:
    # "</" would end the <script> element early; "<!--" / U+2028 are also unsafe inside inline scripts.
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--") \
        .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build_payload(rows: List[Dict], metrics: Dict, escalations: List[Dict], n_feedback: int, config: Dict) -> Dict:
    pw = config["priority_weights"]
    return {
        "rows": [{k: r[k] for k in FIELDS} for r in rows],
        "weights": {"arr": pw["arr_at_risk"], "ret": pw["retention_delta"], "vol": pw["feedback_volume"]},
        "rationale": pw["rationale"],
        "escalations": [{k: e[k] for k in ("feedback_id", "user_id", "category", "issue_tag", "source", "text")}
                        for e in escalations],
        "kpi": {
            "arr_at_risk": sum(r["weighted_arr_usd"] for r in rows),
            "arr_churned": sum(r["churned_arr_usd"] for r in rows),
            "precision": metrics["high_risk_precision"], "recall": metrics["high_risk_recall"],
            "escalations": len(escalations), "feedback": n_feedback,
        },
    }


def render_dashboard(rows, metrics, escalations, n_feedback, config, chart_paths: Dict[str, Path], backend_name: str) -> str:
    payload = build_payload(rows, metrics, escalations, n_feedback, config)
    html = TEMPLATE
    html = html.replace("__DATA__", _json_for_script(payload))
    html = html.replace("__ARR_IMG__", _b64(chart_paths["arr"]))
    html = html.replace("__RET_IMG__", _b64(chart_paths["retention"]))
    html = html.replace("__BACKEND__", "offline mock baseline" if backend_name == "mock" else backend_name)
    return html


def write_dashboard(path: Path, *args, **kwargs) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(*args, **kwargs), encoding="utf-8")
    return path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Product Feedback Triage &amp; Feature Impact Dashboard</title>
<style>
  :root { --bg:#F8FAFC; --card:#FFFFFF; --line:#E2E8F0; --ink:#0F172A; --muted:#64748B; --accent:#2563EB; --accent-soft:#DBEAFE; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; line-height:1.45; }
  .wrap { max-width:1200px; margin:0 auto; padding:28px 20px 48px; }
  h1 { font-size:22px; margin:0 0 4px; letter-spacing:-.01em; }
  .sub { color:var(--muted); font-size:13px; margin:0 0 22px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px 18px; }
  .kpis { display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin-bottom:18px; }
  .kpi .label { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
  .kpi .value { font-size:28px; font-weight:650; margin-top:6px; font-variant-numeric:tabular-nums; }
  .kpi .note { color:var(--muted); font-size:12px; margin-top:2px; font-variant-numeric:tabular-nums; }
  .grid2 { display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-bottom:18px; }
  .grid2 img { width:100%; height:auto; display:block; border-radius:6px; }
  h2 { font-size:15px; margin:0 0 4px; }
  .hint { color:var(--muted); font-size:12.5px; margin:0 0 12px; }
  .sim { display:grid; grid-template-columns:repeat(3,1fr); gap:18px; margin:10px 0 14px; }
  .sim label { display:block; font-size:13px; font-weight:600; }
  .sim .val { float:right; font-variant-numeric:tabular-nums; color:var(--accent); }
  .sim .why { color:var(--muted); font-size:11.5px; margin-top:4px; }
  input[type=range] { width:100%; accent-color:var(--accent); }
  button { border:1px solid var(--line); background:#fff; border-radius:6px; padding:5px 10px; font:inherit; font-size:12.5px; cursor:pointer; color:var(--ink); }
  button:hover { border-color:var(--accent); color:var(--accent); }
  table { width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }
  th, td { padding:8px 10px; border-bottom:1px solid var(--line); text-align:right; white-space:nowrap; }
  th:nth-child(-n+3), td:nth-child(-n+3) { text-align:left; }
  th { color:var(--muted); font-weight:600; font-size:11.5px; text-transform:uppercase; letter-spacing:.03em; }
  tbody tr:hover { background:#F1F5F9; }
  .tier { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11.5px; font-weight:600; }
  .P0 { background:var(--accent); color:#fff; } .P1 { background:var(--accent-soft); color:#1E40AF; } .P2 { background:#F1F5F9; color:var(--muted); }
  .scorebar { display:inline-block; height:6px; background:var(--accent); border-radius:3px; vertical-align:middle; margin-left:8px; }
  .tbl-wrap { overflow-x:auto; }
  .esc { max-height:320px; overflow:auto; }
  .esc li { padding:8px 0; border-bottom:1px solid var(--line); font-size:13px; list-style:none; }
  .esc ul { margin:0; padding:0; }
  .esc .meta { color:var(--muted); font-size:11.5px; font-variant-numeric:tabular-nums; }
  .pill { background:#F1F5F9; border-radius:4px; padding:1px 6px; margin-right:6px; font-size:11.5px; color:#334155; }
  .section { margin-bottom:18px; }
  footer { color:var(--muted); font-size:12px; margin-top:10px; }
  @media (max-width:900px) { .kpis { grid-template-columns:repeat(2,1fr); } .grid2, .sim { grid-template-columns:1fr; } }
</style>
</head>
<body>
<div class="wrap">
  <h1>AI Product Feedback Triage &amp; Feature Impact</h1>
  <p class="sub">Customer voice joined to product telemetry and ARR. Triage backend: <b>__BACKEND__</b>. Synthetic data.</p>

  <div class="kpis">
    <div class="card kpi"><div class="label">Total ARR at risk</div><div class="value" id="kpi-arr"></div><div class="note" id="kpi-arr-note"></div></div>
    <div class="card kpi"><div class="label">Eval precision / recall (high churn)</div><div class="value" id="kpi-eval"></div><div class="note">vs. 40-row gold standard</div></div>
    <div class="card kpi"><div class="label">Urgent churn escalations</div><div class="value" id="kpi-esc"></div><div class="note">high churn-risk bugs and billing</div></div>
    <div class="card kpi"><div class="label">Feedback analyzed</div><div class="value" id="kpi-fb"></div><div class="note">tickets, reviews, NPS, exit surveys</div></div>
  </div>

  <div class="grid2">
    <div class="card"><img alt="ARR at risk by issue" src="data:image/png;base64,__ARR_IMG__"></div>
    <div class="card"><img alt="30-day retention by issue, affected vs unaffected" src="data:image/png;base64,__RET_IMG__"></div>
  </div>

  <div class="card section">
    <h2>Priority weight simulator</h2>
    <p class="hint">Move the sliders to see how the roadmap ranking changes. Weights are normalized, so only their ratio matters. Defaults come from <code>config/scoring_config.json</code>.</p>
    <div class="sim">
      <div><label>ARR weight <span class="val" id="v-arr"></span></label><input type="range" id="w-arr" min="0" max="1" step="0.05"><div class="why" id="why-arr"></div></div>
      <div><label>Retention delta weight <span class="val" id="v-ret"></span></label><input type="range" id="w-ret" min="0" max="1" step="0.05"><div class="why" id="why-ret"></div></div>
      <div><label>Volume weight <span class="val" id="v-vol"></span></label><input type="range" id="w-vol" min="0" max="1" step="0.05"><div class="why" id="why-vol"></div></div>
    </div>
    <p style="margin:0 0 10px"><button id="reset" type="button">Reset to config defaults</button></p>
    <div class="tbl-wrap">
    <table id="roadmap">
      <thead><tr><th>Rank</th><th>Issue</th><th>Category</th><th>Score</th><th>Tier</th><th>ARR impact</th><th>Retention delta</th><th>Affected users</th></tr></thead>
      <tbody></tbody>
    </table>
    </div>
  </div>

  <div class="card section">
    <h2>Urgent escalations</h2>
    <p class="hint" id="esc-hint"></p>
    <div class="esc"><ul id="esc-list"></ul></div>
  </div>
  <footer>Correlational analysis on synthetic data. Score = weighted mean of ARR impact, 30-day retention drop and feedback volume, each scaled 0-1 by its max.</footer>
</div>

<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  var D = JSON.parse(document.getElementById('data').textContent);
  var $ = function (id) { return document.getElementById(id); };
  var usd = function (n) { return '$' + Math.round(n).toLocaleString('en-US'); };
  var pct = function (n) { return (n * 100).toFixed(1) + '%'; };
  var pp = function (n) { return n === null ? 'n/a' : (n >= 0 ? '+' : '') + (n * 100).toFixed(1) + ' pp'; };
  var label = function (t) { return t.replace(/_/g, ' ').replace('cant ', "can't "); };

  $('kpi-arr').textContent = usd(D.kpi.arr_at_risk);
  $('kpi-arr-note').textContent = '+ ' + usd(D.kpi.arr_churned) + ' already churned';
  $('kpi-eval').textContent = pct(D.kpi.precision) + ' / ' + pct(D.kpi.recall);
  $('kpi-esc').textContent = D.kpi.escalations.toLocaleString('en-US');
  $('kpi-fb').textContent = D.kpi.feedback.toLocaleString('en-US');
  $('why-arr').textContent = D.rationale.arr_at_risk;
  $('why-ret').textContent = D.rationale.retention_delta;
  $('why-vol').textContent = D.rationale.feedback_volume;

  var maxOf = function (k) { return Math.max.apply(null, D.rows.map(function (r) { return r[k]; })) || 0; };
  var MAX = { arr: maxOf('arr_impact_usd'), ret: maxOf('retention_drop'), vol: maxOf('affected_users') };
  var sc = function (v, m) { return m > 0 ? v / m : 0; };

  function weights() { return { arr: +$('w-arr').value, ret: +$('w-ret').value, vol: +$('w-vol').value }; }

  function render() {
    var w = weights(), total = w.arr + w.ret + w.vol;
    $('v-arr').textContent = w.arr.toFixed(2); $('v-ret').textContent = w.ret.toFixed(2); $('v-vol').textContent = w.vol.toFixed(2);
    var scored = D.rows.map(function (r) {
      var s = total > 0 ? 100 * (w.arr * sc(r.arr_impact_usd, MAX.arr) + w.ret * sc(r.retention_drop, MAX.ret) + w.vol * sc(r.affected_users, MAX.vol)) / total : 0;
      return { r: r, score: s };
    });
    scored.sort(function (a, b) { return b.score - a.score || (a.r.issue_tag < b.r.issue_tag ? -1 : 1); });
    var tb = document.querySelector('#roadmap tbody');
    tb.textContent = '';
    scored.forEach(function (o, i) {
      var tier = i < 3 ? 'P0' : i < 6 ? 'P1' : 'P2';
      var tr = document.createElement('tr');
      var cells = [String(i + 1), label(o.r.issue_tag), o.r.category.replace(/_/g, ' ') + ' / ' + o.r.product_area, null, null,
                   usd(o.r.arr_impact_usd), pp(o.r.retention_delta), String(o.r.affected_users)];
      cells.forEach(function (c, j) {
        var td = document.createElement('td');
        if (j === 3) {
          td.textContent = o.score.toFixed(1);
          var bar = document.createElement('span'); bar.className = 'scorebar'; bar.style.width = Math.max(2, o.score * 0.6) + 'px';
          td.appendChild(bar);
        } else if (j === 4) {
          var t = document.createElement('span'); t.className = 'tier ' + tier; t.textContent = tier; td.appendChild(t);
        } else { td.textContent = c; }
        tr.appendChild(td);
      });
      tb.appendChild(tr);
    });
  }

  function reset() {
    $('w-arr').value = D.weights.arr; $('w-ret').value = D.weights.ret; $('w-vol').value = D.weights.vol; render();
  }
  ['w-arr', 'w-ret', 'w-vol'].forEach(function (id) { $(id).addEventListener('input', render); });
  $('reset').addEventListener('click', reset);
  reset();

  var shown = D.escalations.slice(0, 25), ul = $('esc-list');
  $('esc-hint').textContent = 'Showing ' + shown.length + ' of ' + D.escalations.length + ' items routed to the escalation queue (full list: output/urgent_escalations.json).';
  shown.forEach(function (e) {
    var li = document.createElement('li');
    var meta = document.createElement('div'); meta.className = 'meta';
    [e.category.replace(/_/g, ' '), label(e.issue_tag)].forEach(function (t) {
      var p = document.createElement('span'); p.className = 'pill'; p.textContent = t; meta.appendChild(p);
    });
    meta.appendChild(document.createTextNode(e.user_id + ' \u00b7 ' + e.source.replace(/_/g, ' ') + ' \u00b7 ' + e.feedback_id));
    var txt = document.createElement('div'); txt.textContent = e.text;
    li.appendChild(meta); li.appendChild(txt); ul.appendChild(li);
  });
})();
</script>
</body>
</html>
"""
