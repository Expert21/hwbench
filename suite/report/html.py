"""Self-contained HTML report: spec cards, results, findings, inline-SVG time-series charts."""

from __future__ import annotations

import html
import json
import re
import math

from .md import (hardware_rows, friendly_col, _fmt, _delta, STEP_ICON, UNITS_LEGEND, spread_txt, usual_txt,
                 previous_text, phase_compare_notes, finding_details, telemetry_line, CONFIDENCE_HELP)
from .. import preflight as PRE
from ..plan import summary_rows
from .. import memsweep as MS

CHARTS = [
    # id, title, unit, [(column, label)], threshold key(s)
    ("cpu_temp", "CPU temperature", "°C", [("cpu_temp", "Tctl / package"), ("cpu_ccd_max", "Hottest CCD / core")],
     [("cpu_tjmax", "limit")]),
    ("cpu_clk", "CPU clock", "MHz", [("cpu_mhz_avg", "Average of all cores"), ("cpu_mhz_max", "Fastest core")], []),
    ("cpu_pw", "CPU package power", "W", [("cpu_pkg_w", "Package")], []),
    ("gpu_temp", "GPU temperature", "°C", [("gpu0_edge", "Edge"), ("gpu0_junction", "Hotspot (junction)"),
                                           ("gpu0_mem", "Memory")], [("gpu0_junction_crit", "hotspot limit")]),
    ("gpu_clk", "GPU core clock", "MHz", [("gpu0_sclk", "Core clock")], []),
    ("gpu_pw", "GPU power", "W", [("gpu0_power_w", "Board power")], [("gpu0_power_cap_w", "power cap")]),
    ("load", "Utilisation", "%", [("cpu_load", "CPU load"), ("gpu0_busy", "GPU busy")], []),
    ("nvme", "Storage temperature", "°C", "NVME", "NVME"),
]

SEV = {"throttling": ("critical", "✖", "Throttling"), "warning": ("warning", "⚠", "Warning"),
       "info": ("info", "ℹ", "Info"), "ok": ("good", "✓", "OK")}

TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
.viz-root{color-scheme:light;--surface-0:#f6f6f4;--surface-1:#ffffff;--border:#e3e3e0;--grid:#ececea;
 --text-primary:#191919;--text-secondary:#666;--band:#f1f1ee;
 --series-1:#257de0;--series-2:#f47230;--series-3:#00b894;
 --good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;--info:#666}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;
 --surface-0:#111;--surface-1:#191919;--border:#2c2c2c;--grid:#262626;--text-primary:#efefef;--text-secondary:#9c9c9c;
 --band:#202020;--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;--info:#9c9c9c}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-0:#111;--surface-1:#191919;--border:#2c2c2c;
 --grid:#262626;--text-primary:#efefef;--text-secondary:#9c9c9c;--band:#202020;--series-1:#338ced;
 --series-2:#e76624;--series-3:#00a888;--info:#9c9c9c}
*{box-sizing:border-box}
body{margin:0}
.viz-root{background:var(--surface-0);color:var(--text-primary);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;
 min-height:100vh;padding:28px clamp(12px,4vw,48px)}
h1{font-size:22px;margin:0 0 4px} h2{font-size:16px;margin:32px 0 12px}
.sub{color:var(--text-secondary)}
.card{background:var(--surface-1);border:1px solid var(--border);border-radius:10px;padding:16px}
.verdict{display:flex;gap:12px;align-items:center;font-size:17px;font-weight:600;margin:18px 0}
.badge{display:inline-flex;align-items:center;gap:6px;font-weight:600;white-space:nowrap}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));gap:16px}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--text-secondary);font-weight:500;font-size:12px;text-transform:uppercase;letter-spacing:.03em}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.up{color:var(--good)} .down{color:var(--critical)}
.note{color:var(--text-secondary);font-size:12px}
.chart h3{margin:0 0 2px;font-size:14px}
.legend{display:flex;flex-wrap:wrap;gap:14px;margin:6px 0 4px;color:var(--text-secondary);font-size:12px}
.legend i{display:inline-block;width:14px;height:2px;vertical-align:middle;margin-right:5px}
.legend i.dash{background:none;border-top:2px dashed var(--text-secondary);height:0}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--text-secondary);font-size:11px}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:8px;
 padding:8px 10px;font-size:12px;box-shadow:0 4px 16px rgba(0,0,0,.15);display:none;z-index:10;min-width:160px}
.tip b{display:block;margin-bottom:4px}
.tip .row{display:flex;justify-content:space-between;gap:14px}
.tip .sw{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
details summary{cursor:pointer;color:var(--text-secondary)}
.toggle{float:right;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);
 border-radius:6px;padding:4px 10px;cursor:pointer}
</style></head>
<body><div class="viz-root">
<button class="toggle" onclick="toggleTheme()">Light / dark</button>
<h1>__TITLE__</h1>
<div class="sub">__SUBTITLE__</div>
<div class="card verdict">__VERDICT__</div>

<h2>Throttling &amp; findings</h2>
<div class="card"><table><thead><tr><th style="width:130px">Severity</th><th style="width:90px">Component</th><th>Finding</th><th style="width:100px">Confidence</th></tr></thead>
<tbody>__FINDINGS__</tbody></table><p class="note">__CONFHELP__</p></div>

<h2>Hardware</h2>
<div class="card"><table><tbody>__HARDWARE__</tbody></table></div>
__PREFLIGHT__
<h2>Sensors over time</h2>
<p class="note">Shaded bands mark each benchmark phase. Dashed lines are hardware limits. Red markers show where throttling was detected. Hover a chart to read the exact values.</p>
<div class="grid2" id="charts"></div>

<h2>Benchmark results</h2>
<div class="card"><table><thead><tr><th>Phase</th><th>Tool</th><th>Metric</th><th style="text-align:right">Result</th><th style="text-align:right">vs last run</th></tr></thead>
<tbody>__RESULTS__</tbody></table>__PREV__<p class="note">__UNITS__</p></div>

__NETSTEPS__
<h2>Cross-checks</h2>
<p class="note">When several tools measure the same thing they're compared here. ★ = most trustworthy source, ✖ = physically impossible for this hardware.</p>
__CROSS__

__MEMSWEEP__
<h2>Sensor table by phase</h2>
<div class="card"><details><summary>Show min / avg / max for every sensor in every phase</summary>__STATS__</details>
<p class="note">Every reading is also in <code>samples.csv</code> next to this file.</p></div>

<h2>Coverage</h2>
<div class="card"><table><thead><tr><th>Component</th><th>Tool</th><th>Outcome</th><th>Detail</th></tr></thead>
<tbody>__COVERAGE__</tbody></table></div>

<h2>Run plan</h2>
<div class="card"><details><summary>Options chosen from your hardware, and why</summary><table><tbody>__PLAN__</tbody></table></details></div>

<h2>Tools</h2>
<div class="card"><table><thead><tr><th>Pool</th><th>Tool</th><th>Status</th><th>Used for</th><th>Detail</th></tr></thead>
<tbody>__TOOLS__</tbody></table></div>
<div class="tip" id="tip"></div>
</div>
<script>
const DATA = __DATA__;
function toggleTheme(){const r=document.documentElement;const dark=r.dataset.theme?r.dataset.theme==="dark":matchMedia("(prefers-color-scheme: dark)").matches;r.dataset.theme=dark?"light":"dark";}
const NS="http://www.w3.org/2000/svg";
function el(tag,attrs,parent){const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);if(parent)parent.appendChild(e);return e;}
function niceTicks(lo,hi,n){const span=hi-lo||1;const step0=span/n;const mag=Math.pow(10,Math.floor(Math.log10(step0)));
 const step=[1,2,2.5,5,10].map(m=>m*mag).find(s=>s>=step0);const out=[];for(let v=Math.ceil(lo/step)*step;v<=hi+1e-9;v+=step)out.push(+v.toFixed(6));return out;}
function fmtT(s){const m=Math.floor(s/60),r=Math.round(s%60);return m?`${m}m${String(r).padStart(2,"0")}`:`${r}s`;}
const tip=document.getElementById("tip");
// report data (GPU names, phase titles ...) only ever goes in as text, never as HTML
function mk(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function setTip(title,rows){tip.replaceChildren(mk("b",null,title));rows.forEach(r=>{const row=mk("div","row");const l=mk("span");
 const sw=mk("span","sw");sw.style.background=`var(--series-${r.s})`;l.append(sw,document.createTextNode(r.l));row.append(l,mk("span",null,r.v));tip.append(row);});}
function chart(cfg){
 const rows=DATA.samples;const series=cfg.series.filter(s=>rows.some(r=>r[s.col]!=null));
 if(!series.length)return;
 const box=document.createElement("div");box.className="card chart";document.getElementById("charts").appendChild(box);
 {const h3=mk("h3",null,cfg.title+" ");h3.append(mk("span","note",`(${cfg.unit})`));box.append(h3);}
 const leg=document.createElement("div");leg.className="legend";box.appendChild(leg);
 series.forEach((s,i)=>{leg.insertAdjacentHTML("beforeend",`<span><i style="background:var(--series-${i+1})"></i>${s.label}</span>`)});
 const refs=cfg.refs.filter(r=>r.value!=null);
 refs.forEach(r=>leg.insertAdjacentHTML("beforeend",`<span><i class="dash"></i>${r.label} ${r.value} ${cfg.unit}</span>`));
 const W=560,H=210,m={l:44,r:12,t:18,b:24};
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":cfg.title},box);
 const t0=rows[0].t,t1=rows[rows.length-1].t;
 let lo=Infinity,hi=-Infinity;
 series.forEach(s=>rows.forEach(r=>{const v=r[s.col];if(v!=null){lo=Math.min(lo,v);hi=Math.max(hi,v);}}));
 refs.forEach(r=>{hi=Math.max(hi,r.value);});
 if(cfg.unit==="%"){lo=0;hi=100;} else if(cfg.zero){lo=0;hi=hi*1.08||1;} else {const pad=(hi-lo)*0.08||1;lo=Math.max(0,lo-pad);hi=hi+pad;}
 const x=t=>m.l+(t-t0)/((t1-t0)||1)*(W-m.l-m.r);
 const y=v=>m.t+(1-(v-lo)/((hi-lo)||1))*(H-m.t-m.b);
 // phase bands
 DATA.phases.forEach((p,i)=>{if(p.t_end==null)return;const a=x(Math.max(p.t_start,t0)),b=x(Math.min(p.t_end,t1));if(b-a<1)return;
  el("rect",{x:a,y:m.t,width:b-a,height:H-m.t-m.b,fill:i%2?"var(--band)":"transparent"},svg);
  if(b-a>34){const tx=el("text",{x:a+3,y:m.t-5},svg);tx.textContent=p.short;}});
 // grid + y axis
 niceTicks(lo,hi,4).forEach(v=>{el("line",{x1:m.l,x2:W-m.r,y1:y(v),y2:y(v),stroke:"var(--grid)","stroke-width":1},svg);
  const tx=el("text",{x:m.l-6,y:y(v)+4,"text-anchor":"end"},svg);tx.textContent=v;});
 niceTicks(t0,t1,6).forEach(v=>{const tx=el("text",{x:x(v),y:H-6,"text-anchor":"middle"},svg);tx.textContent=fmtT(v);});
 // thresholds
 refs.forEach(r=>{el("line",{x1:m.l,x2:W-m.r,y1:y(r.value),y2:y(r.value),stroke:"var(--text-secondary)","stroke-width":1.2,"stroke-dasharray":"5 4"},svg);});
 // lines (gaps where data is missing)
 series.forEach((s,i)=>{let d="",pen=false;rows.forEach(r=>{const v=r[s.col];if(v==null){pen=false;return;}
   d+=(pen?"L":"M")+x(r.t).toFixed(1)+","+y(v).toFixed(1);pen=true;});
  el("path",{d,fill:"none",stroke:`var(--series-${i+1})`,"stroke-width":2,"stroke-linejoin":"round","stroke-linecap":"round"},svg);});
 // throttle markers
 DATA.markers.filter(k=>cfg.components.includes(k.component)).forEach(k=>{const xx=x(k.t);
  el("line",{x1:xx,x2:xx,y1:m.t,y2:H-m.b,stroke:"var(--critical)","stroke-width":1.5,"stroke-dasharray":"2 3"},svg);
  el("circle",{cx:xx,cy:m.t+6,r:5,fill:"var(--critical)",stroke:"var(--surface-1)","stroke-width":2},svg);});
 // hover layer
 const cross=el("line",{y1:m.t,y2:H-m.b,stroke:"var(--text-secondary)","stroke-width":1,visibility:"hidden"},svg);
 const dots=series.map((s,i)=>el("circle",{r:4,fill:`var(--series-${i+1})`,stroke:"var(--surface-1)","stroke-width":2,visibility:"hidden"},svg));
 const hit=el("rect",{x:m.l,y:0,width:W-m.l-m.r,height:H,fill:"transparent"},svg);
 function move(ev){const pt=svg.createSVGPoint();pt.x=ev.clientX;pt.y=ev.clientY;const p=pt.matrixTransform(svg.getScreenCTM().inverse());
  const t=t0+(p.x-m.l)/(W-m.l-m.r)*(t1-t0);let lo2=0,hi2=rows.length-1;while(hi2-lo2>1){const mid=(lo2+hi2)>>1;if(rows[mid].t<t)lo2=mid;else hi2=mid;}
  const r=Math.abs(rows[lo2].t-t)<Math.abs(rows[hi2].t-t)?rows[lo2]:rows[hi2];
  cross.setAttribute("x1",x(r.t));cross.setAttribute("x2",x(r.t));cross.setAttribute("visibility","visible");
  const trows=[];
  series.forEach((s,i)=>{const v=r[s.col];const dt=dots[i];if(v==null){dt.setAttribute("visibility","hidden");}else{dt.setAttribute("cx",x(r.t));dt.setAttribute("cy",y(v));dt.setAttribute("visibility","visible");}
   trows.push({s:i+1,l:s.label,v:v==null?"—":v+" "+cfg.unit});});
  setTip(`${fmtT(r.t)} · ${DATA.phaseTitles[r.phase]||r.phase}`,trows);tip.style.display="block";const tx=ev.clientX+16,ty=ev.clientY+12;
  tip.style.left=Math.min(tx,innerWidth-tip.offsetWidth-8)+"px";tip.style.top=Math.min(ty,innerHeight-tip.offsetHeight-8)+"px";}
 hit.addEventListener("pointermove",move);
 hit.addEventListener("pointerleave",()=>{tip.style.display="none";cross.setAttribute("visibility","hidden");dots.forEach(d=>d.setAttribute("visibility","hidden"));});
}
DATA.charts.forEach(chart);

document.querySelectorAll("svg.sweep [data-tip]").forEach(c=>{
 c.addEventListener("mousemove",ev=>{const d=JSON.parse(c.dataset.tip);setTip(d.h,d.rows);
  tip.style.display="block";tip.style.left=Math.min(ev.clientX+14,innerWidth-200)+"px";tip.style.top=(ev.clientY+14)+"px";});
 c.addEventListener("mouseleave",()=>{tip.style.display="none";});});
</script></body></html>
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _chart_configs(data: dict) -> list[dict]:
    th = data.get("thresholds", {})
    cols = data.get("columns", [])
    out = []
    comp = {"cpu": ["CPU"], "gpu": ["GPU"], "load": ["CPU", "GPU"], "nvme": ["Storage"]}
    for cid, title, unit, series, refs in CHARTS:
        if series == "NVME":
            series = [(c, c.replace("_temp", "")) for c in cols if c.endswith("_temp") and c.startswith("nvme")][:3]
            refs = []
            maxes = {th.get(f"{c}_max") for c, _ in series if th.get(f"{c}_max")}
            if len(maxes) == 1:
                refs = [(f"{series[0][0]}_max", "throttle point")]
        key = cid.split("_")[0]
        g0 = (th.get("gpu_names") or {}).get("gpu0")
        if key == "gpu" and isinstance(g0, dict) and g0.get("name"):
            title = f"{title} — {g0['name']}"
        out.append({
            "title": title, "unit": unit,
            "series": [{"col": c, "label": l} for c, l in series],
            "refs": [{"label": l, "value": round(th[k], 1) if isinstance(th.get(k), (int, float)) else None}
                     for k, l in refs],
            "components": comp.get(key, comp.get(cid, [])),
            "zero": unit in ("W", "MHz"),
        })
    return out


def _sweep_data(data: dict):
    ph = next((p for p in data.get("phases", []) if p["name"] == "mem"
               and (p.get("extra") or {}).get("sysbench_sweep", {}).get("analysis")), None)
    return ph["extra"]["sysbench_sweep"] if ph else None


def _memsweep_html(data: dict) -> str:
    """Two log-log small multiples (read, write): GB/s vs working set, 1 thread vs all threads."""
    sw = _sweep_data(data)
    if not sw:
        return ""
    an, caches = sw["analysis"], sw.get("caches") or {}
    tkeys = sorted(an, key=int)
    lab = {t: "1 thread" if t == "1" else f"{t} threads" for t in tkeys}
    ser = {t: i + 1 for i, t in enumerate(tkeys)}
    allp = [pt for t in tkeys for o in ("read", "write") for pt in (an[t].get(o) or {}).get("points", [])]
    if not allp:
        return ""
    xs = [p[0] for p in allp]
    x0, x1 = math.log2(min(xs)), math.log2(max(xs))
    W, H, m = 560, 270, {"l": 52, "r": 14, "t": 30, "b": 30}

    def xpos(v):
        return m["l"] + (math.log2(v) - x0) / max(x1 - x0, 1) * (W - m["l"] - m["r"])
    refs = [("L3", caches.get("l3"))]
    if caches.get("l2_total") and caches.get("l3"):
        refs.append(("L2+L3", caches["l2_total"] + caches["l3"]))
    charts = []
    for oper in ("read", "write"):
        ys = [p[1] for t in tkeys for p in (an[t].get(oper) or {}).get("points", [])]
        if not ys:
            continue
        y0, y1 = math.floor(math.log10(min(ys))), math.ceil(math.log10(max(ys)))

        def ypos(v):
            return m["t"] + (y1 - math.log10(v)) / max(y1 - y0, 1) * (H - m["t"] - m["b"])
        g = [f"<svg class='sweep' viewBox='0 0 {W} {H}' role='img' aria-label='sysbench {oper} GB/s by working set'>"]
        for e in range(y0, y1 + 1):   # decade gridlines
            yy = ypos(10 ** e)
            g.append(f"<line x1='{m['l']}' x2='{W - m['r']}' y1='{yy:.1f}' y2='{yy:.1f}' stroke='var(--grid)'/>"
                     f"<text x='{m['l'] - 6}' y='{yy + 4:.1f}' text-anchor='end'>{10 ** e:g}</text>")
        b = 1 << int(math.ceil(x0))
        while b <= 2 ** x1:   # x ticks every 4x
            g.append(f"<text x='{xpos(b):.1f}' y='{H - 8}' text-anchor='middle'>{_e(MS.human(b))}</text>")
            b *= 4
        for i, (name, v) in enumerate(refs):   # first label left of its line, second right: they sit close
            if v and 2 ** x0 <= v <= 2 ** x1:
                xx = xpos(v)
                tx, anchor = (xx - 4, "end") if i == 0 else (xx + 4, "start")
                g.append(f"<line x1='{xx:.1f}' x2='{xx:.1f}' y1='{m['t']}' y2='{H - m['b']}' stroke='var(--text-secondary)' "
                         f"stroke-dasharray='5 4' stroke-width='1.2'/>"
                         f"<text x='{tx:.1f}' y='{m['t'] + 10}' text-anchor='{anchor}'>{name}</text>")
        hover = {}
        for t in tkeys:
            pts = (an[t].get(oper) or {}).get("points", [])
            if not pts:
                continue
            d = "M" + " L".join(f"{xpos(x):.1f},{ypos(y):.1f}" for x, y in pts)
            g.append(f"<path d='{d}' fill='none' stroke='var(--series-{ser[t]})' stroke-width='2' "
                     "stroke-linejoin='round' stroke-linecap='round'/>")
            for x, y in pts:
                g.append(f"<circle cx='{xpos(x):.1f}' cy='{ypos(y):.1f}' r='4' fill='var(--series-{ser[t]})' "
                         "stroke='var(--surface-1)' stroke-width='2'/>")
                hover.setdefault(x, []).append({"s": ser[t], "l": lab[t], "v": f"{y:,.1f} GB/s"})
            lx, ly = pts[0]   # direct label at the line start: the lines meet at RAM speed on the right
            g.append(f"<text x='{xpos(lx):.1f}' y='{ypos(ly) - 10:.1f}' text-anchor='start'>{_e(lab[t])}</text>")
        for x, rows in hover.items():   # one hit column per working-set size, wider than the marks
            tip = json.dumps({"h": f"working set {MS.human(x)}", "rows": rows})
            g.append(f"<rect data-tip='{_e(tip)}' x='{xpos(x) - 10:.1f}' y='{m['t']}' width='20' "
                     f"height='{H - m['t'] - m['b']}' fill='transparent'/>")
        g.append(f"<text x='{m['l'] - 6}' y='{m['t'] - 16}' text-anchor='end'>GB/s</text></svg>")
        charts.append(f"<div class='card chart'><h3>{oper.capitalize()}s</h3><div class='legend'>"
                      + "".join(f"<span><i style='background:var(--series-{ser[t]})'></i>{_e(lab[t])}</span>" for t in tkeys)
                      + "<span><i class='dash'></i>cache size</span></div>" + "".join(g) + "</div>")
    rows = []
    for x in sorted({p[0] for p in allp}):
        cells = []
        for t in tkeys:
            for o in ("read", "write"):
                v = next((p[1] for p in (an[t].get(o) or {}).get("points", []) if p[0] == x), None)
                cells.append(f"<td class='num'>{'' if v is None else f'{v:,.1f}'}</td>")
        rows.append(f"<tr><td>{_e(MS.human(x))}</td>{''.join(cells)}</tr>")
    head = "".join(f"<th style='text-align:right'>{_e(lab[t])} {o}</th>" for t in tkeys for o in ("read", "write"))
    return ("<h2>Memory hierarchy (sysbench block-size sweep)</h2><p class='note'>sysbench re-reads (or re-writes) "
            "a buffer of a chosen size; total working set = threads × buffer size (x axis, log scale). Flat on the "
            "left = data on-chip, where sysbench's 8-byte loop is the limit, so L1/L2/L3 look the same; the drop is "
            "where data no longer fits in the caches; flat on the right = RAM speed. Hover for values.</p>"
            f"<div class='grid2'>{''.join(charts)}</div><div class='card' style='margin-top:16px'><details><summary>"
            f"Table view (GB/s)</summary><table><thead><tr><th>Working set</th>{head}</tr></thead><tbody>"
            f"{''.join(rows)}</tbody></table></details></div>")


def _spread_title(r: dict) -> str:
    sp = r.get("spread") or {}
    return (f"spread over {sp.get('n')} values: min {_fmt(sp.get('min'))}, max {_fmt(sp.get('max'))}"
            + (f"; from the {sp['source']}" if sp.get("source") else ""))


def _preflight_html(data: dict) -> str:
    lines = PRE.summary_lines((data.get("specs") or {}).get("preflight"))
    if not lines:
        return ""
    return ("<h2>Before the run</h2><div class='card'><ul style='margin:0;padding-left:18px'>"
            + "".join(f"<li class='note'>{_e(x)}</li>" for x in lines) + "</ul></div>")


def render(data: dict, samples: list[dict]) -> str:
    meta = data["meta"]
    title = f"System benchmark — {meta.get('hostname')}"
    sub = (f"{meta.get('started')} · {'quick' if meta.get('quick') else 'full'} run · status: {meta.get('status')}")

    sev_worst = next((f["severity"] for f in data.get("findings", [])), "ok")
    role, icon, _ = SEV.get(sev_worst if sev_worst != "info" else "ok", SEV["ok"])
    verdict = (f'<span class="badge" style="color:var(--{role})"><span class="dot" style="background:var(--{role})">'
               f'</span>{icon}</span><span>{_e(data.get("verdict") or "Run incomplete")}</span>')

    frows = []
    for f in data.get("findings", []):
        role, icon, label = SEV.get(f["severity"], SEV["info"])
        frows.append(f'<tr><td><span class="badge"><span class="dot" style="background:var(--{role})"></span>'
                     f'{icon} {label}</span></td><td>{_e(f["component"])}</td>'
                     f'<td><b>{_e(f["title"])}</b><br><span class="note">{_e(f["detail"])}</span>'
                     + (f'<details><summary>Evidence</summary><ul>'
                        + "".join(f"<li class='note'><b>{_e(k)}:</b> {_e(v)}</li>" for k, v in finding_details(f))
                        + '</ul></details>' if finding_details(f) else '')
                     + f'</td><td class="note">{_e(f.get("confidence", ""))}</td></tr>')
    if not frows:
        frows.append('<tr><td colspan="4" class="note">No findings.</td></tr>')

    hw = "".join(f"<tr><th style='width:180px'>{_e(k)}</th><td>{_e(v)}</td></tr>"
                 for k, v in hardware_rows(data.get("specs", {})))

    cmp = data.get("comparison", {})
    hist = data.get("history") or {}
    rrows = []
    for ph in data.get("phases", []):
        if not ph["results"]:
            rrows.append(f"<tr><td>{_e(ph['title'])}</td><td colspan='4' class='note'>{_e(ph['status'])}"
                         f"{' — ' + _e('; '.join(ph['notes'])) if ph['notes'] else ''}</td></tr>")
            continue
        for i, r in enumerate(ph["results"]):
            key = f"{ph['name']}|{r['tool']}|{r['metric']}"
            d = cmp.get(key)
            delta = _delta(d, r["better"])
            cls = "up" if delta.startswith("▲") else "down" if delta.startswith("▼") else ""
            low = " <span class='note'>(low confidence)</span>" if r.get("confidence") == "low" else ""
            sp = spread_txt(r)
            sp_html = f" <span class='note' title='{_e(_spread_title(r))}'>{_e(sp.strip())}</span>" if sp else ""
            usual = usual_txt(hist.get(key))
            usual_html = f"<br><span class='note'>{_e(usual)}</span>" if usual else ""
            rrows.append(f"<tr><td>{_e(ph['title']) if i == 0 else ''}</td><td>{_e(r['tool'])}</td>"
                         f"<td>{_e(r['metric'])}{low}</td><td class='num'>{_e(_fmt(r['value']))} {_e(r['unit'])}"
                         f"{sp_html}</td><td class='num {cls}'>{_e(delta)}{usual_html}</td></tr>")
        for n in ph["notes"]:
            rrows.append(f"<tr><td></td><td colspan='4' class='note'>{_e(n)}</td></tr>")
        for why in phase_compare_notes(ph, cmp):
            rrows.append(f"<tr><td></td><td colspan='4' class='note'>vs last run: {_e(why)}</td></tr>")
    prev = f"<p class='note'>{_e(previous_text(data))}</p>" if previous_text(data) else ""

    titles = {p["name"]: p["title"] for p in data.get("phases", [])}
    gpu_names = data.get("thresholds", {}).get("gpu_names", {})
    stat_html = []
    for ph, stats in data.get("sensor_stats", {}).items():
        stat_html.append(f"<h3 style='font-size:13px;margin:16px 0 6px'>{_e(titles.get(ph, ph))}</h3><table>"
                         "<thead><tr><th>Sensor</th><th style='text-align:right'>Min</th>"
                         "<th style='text-align:right'>Avg</th><th style='text-align:right'>Max</th></tr></thead><tbody>")
        for c, v in stats.items():
            stat_html.append(f"<tr><td>{_e(friendly_col(c, gpu_names))}</td><td class='num'>{v['min']:g}</td><td class='num'>{v['avg']:g}</td>"
                             f"<td class='num'>{v['max']:g}</td></tr>")
        stat_html.append("</tbody></table>")

    trows = "".join(f"<tr><td>{_e(t['pool'])}</td><td>{_e(t['tool'])}</td><td>{_e(t['status'])}</td>"
                    f"<td>{_e(t['purpose'])}</td><td class='note'>{_e(t.get('version') or t.get('note') or '')}</td></tr>"
                    for t in data.get("tools", []))

    cross = []
    for c in data.get("crosschecks") or []:
        role = "warning" if c.get("severity") == "warning" else "good"
        ceil = (f"<p class='note'>Hardware ceiling: <b>{_e(c['ceiling']['value'])} {_e(c['unit'])}</b>. "
                f"{_e(c['ceiling']['why'])}.</p>" if c.get("ceiling") else "")
        rows = []
        for s_ in c.get("sources", []):
            mark = "★" if s_.get("reference") else ("✖" if s_.get("impossible") else "")
            vs = f"{s_['vs_reference_pct']:+.1f}%" if "vs_reference_pct" in s_ else ""
            why = "; ".join(x for x in (s_.get("trust"), s_.get("note")) if x)
            rows.append(f"<tr><td>{mark}</td><td>{_e(s_['tool'])}</td><td>{_e(s_['metric'])}</td>"
                        f"<td class='num'>{_e(_fmt(s_['value']))} {_e(c['unit'])}</td><td class='num'>{vs}</td>"
                        f"<td class='note'>{_e(why)}</td></tr>")
        cross.append(f"<div class='card'><h3 style='font-size:14px;margin:0 0 8px'>"
                     f"<span class='dot' style='background:var(--{role})'></span> {_e(c['quantity'])}</h3>{ceil}"
                     "<table><thead><tr><th></th><th>Tool</th><th>Measurement</th><th style='text-align:right'>"
                     "Value</th><th style='text-align:right'>vs ★</th><th>Why / note</th></tr></thead><tbody>"
                     + "".join(rows) + f"</tbody></table><p><b>Verdict:</b> {_e(c['verdict'])}</p></div>")
    cov = "".join(f"<tr><td>{_e(r['component'])}</td><td>{_e(r['tool'])}</td><td>{_e(r['status'])}</td>"
                  f"<td class='note'>{_e(r['detail'])}</td></tr>"
                  for r in sorted(data.get("coverage") or [], key=lambda r: (r["component"], r["tool"])))
    plan_html = "".join(f"<tr><td>{_e(c)}</td><td>{_e(k)}</td><td class='note'>{_e(v)}</td></tr>"
                        for c, k, v in summary_rows(data.get("plan") or {}))

    keep_cols = {"t", "phase"} | {s["col"] for c in _chart_configs(data) for s in c["series"]}
    slim = [{k: v for k, v in r.items() if k in keep_cols} for r in samples]
    if len(slim) > 4000:   # keep the page light on very long runs
        step = len(slim) // 4000 + 1
        slim = slim[::step]

    def _short(name: str) -> str:
        if name.startswith("disk_") and name.count("_") >= 2:
            dev, job = name[5:].rsplit("_", 1)
            jobs = {"seqwrite": "seq W", "seqread": "seq R", "randread": "4K R", "randwrite": "4K W"}
            return f"{dev[:7]} {jobs.get(job, job)}"
        return short.get(name, name)
    short = {"idle": "idle", "cpu_stress_all": "CPU all", "cpu_single": "CPU 1T", "cpu_multi": "CPU MT", "cpu_sustained": "CPU load",
             "mem": "RAM", "disk_seqwrite": "seq W", "disk_seqread": "seq R", "disk_randread": "4K R",
             "disk_randwrite": "4K W", "gpu_graphics": "GPU", "gpu_compute": "compute",
             "gpu_sustained": "GPU load", "net": "net", "cooldown": "cooldown"}
    js = {
        "samples": slim,
        "phases": [{"name": p["name"], "short": _short(p["name"]), "t_start": p["t_start"],
                    "t_end": p["t_end"]} for p in data.get("phases", []) if p["status"] not in ("skipped", "unsupported", "pending")],
        "phaseTitles": {**titles, "-": "between phases", "setup": "setup"},
        "markers": [{"t": f["t"], "component": f["component"]} for f in data.get("findings", [])
                    if f["severity"] == "throttling" and f.get("t") is not None],
        "charts": _chart_configs(data),
    }
    payload = json.dumps(js, separators=(",", ":")).replace("</", "<\\/")

    net_html = ""
    for ph in data.get("phases", []):
        steps = (ph.get("extra") or {}).get("steps")
        if steps:
            rows = "".join(
                f"<tr><td>{i}</td><td>{_e(s['step'])}</td>"
                f"<td class='{'down' if s['status'] in ('failed', 'partial') else 'up' if s['status'] == 'ok' else 'note'}'>"
                f"{_e(STEP_ICON.get(s['status'], s['status']))}</td><td>{_e(s['evidence'])}</td></tr>"
                for i, s in enumerate(steps, 1))
            net_html += (f"<h2>Network test steps</h2><p class='note'>{_e(ph['title'])}: each part of the test on "
                         "its own, lowest layer first.</p><div class='card'><table><thead><tr><th>#</th><th>Step"
                         f"</th><th>Result</th><th>Evidence</th></tr></thead><tbody>{rows}</tbody></table></div>")
    # one pass over the template, so report text that happens to contain "__RESULTS__" etc. is never
    # treated as a placeholder
    parts = {"__TITLE__": _e(title), "__SUBTITLE__": _e(sub), "__VERDICT__": verdict,
                 "__FINDINGS__": "".join(frows), "__HARDWARE__": hw,
                 "__PREFLIGHT__": _preflight_html(data), "__UNITS__": _e(UNITS_LEGEND), "__RESULTS__": "".join(rrows),
                 "__PREV__": prev, "__STATS__": "".join(stat_html), "__TOOLS__": trows,
                 "__CROSS__": "".join(cross) or "<div class='card note'>No overlapping measurements.</div>",
                 "__COVERAGE__": cov, "__PLAN__": plan_html, "__NETSTEPS__": net_html,
                 "__MEMSWEEP__": _memsweep_html(data),
                 "__CONFHELP__": _e(f"Confidence: {CONFIDENCE_HELP}."
                                    + (f" Diagnostic rules v{meta['rules_version']}." if meta.get("rules_version") else "")
                                    + (f" {telemetry_line(meta.get('telemetry'))}" if telemetry_line(meta.get("telemetry"))
                                       else "")),
                 "__DATA__": payload}
    return re.sub(r"__[A-Z]+__", lambda m: parts.get(m.group(0), m.group(0)), TEMPLATE)
