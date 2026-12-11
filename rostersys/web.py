"""Web interface for the roster system.

Uses only the Python standard library (http.server) so the app has zero
dependencies and runs anywhere with `python app.py`.

Routes
------
GET  /                    redirect to the company view for the default month
GET  /roster              roster grid, coverage matrix and conflicts
                          query: month, view (company|pod|brand|process|employee),
                          pod, brand, proc, emp
POST /absence             mark leave / unavailability and repair affected days
POST /edit                manual cell edit, validated before it is accepted
POST /regenerate          rebuild the whole month from scratch (shows churn)
GET  /export.csv          roster as CSV for the month
GET  /api/summary         JSON summary for the month
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from .engine import (ABSENCE_KINDS, WORK, WO, SPARE, FREE, LEAVE, UNAVAIL, COMP,
                     WEEKDAY_NAMES, apply_absence, cell_label, diff, generate,
                     load_config, set_cell, summary, _snapshot)
from . import sample_data

MONTHS = ["2026-12", "2027-01", "2027-02", "2027-03"]
DEFAULT_MONTH = "2027-01"
CONFIG_PATH = os.environ.get("ROSTER_CONFIG", os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "config.json"))

_fallback = {"pods": sample_data.PODS, "brands": sample_data.BRANDS,
             "holidays": sample_data.HOLIDAYS, "employees": sample_data.EMPLOYEES}

STATE = {
    "cfg": load_config(CONFIG_PATH, _fallback),
    "rosters": {},
    "flash": "",
}


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def roster_for(month: str):
    if month not in STATE["rosters"]:
        STATE["rosters"][month] = generate(STATE["cfg"], month)
    return STATE["rosters"][month]


# --------------------------------------------------------------------------
# View filtering
# --------------------------------------------------------------------------
def visible_employees(cfg, view, q):
    if view == "pod" and q.get("pod") in cfg.pods:
        return sorted(e for e, i in cfg.employees.items() if i["pod"] == q["pod"])
    if view == "brand" and q.get("brand") in cfg.brands:
        members = set()
        for (b, _p) in cfg.procs:
            if b == q["brand"]:
                members |= cfg.qual[(b, _p)]
        return sorted(members)
    if view == "process" and q.get("brand") and q.get("proc"):
        return sorted(cfg.qual.get((q["brand"], q["proc"]), set()))
    if view == "employee" and q.get("emp") in cfg.employees:
        return [q["emp"]]
    return sorted(cfg.employees)


def visible_procs(cfg, view, q):
    if view == "pod" and q.get("pod") in cfg.pods:
        return [k for k in cfg.procs if cfg.brands[k[0]]["pod"] == q["pod"]]
    if view == "brand" and q.get("brand") in cfg.brands:
        return [k for k in cfg.procs if k[0] == q["brand"]]
    if view == "process" and q.get("brand") and q.get("proc"):
        return [(q["brand"], q["proc"])] if (q["brand"], q["proc"]) in cfg.proc_def else []
    if view == "employee" and q.get("emp") in cfg.employees:
        return cfg.emp_procs[q["emp"]]
    return cfg.procs


CSS = """
body{font-family:system-ui,Arial,sans-serif;margin:0;background:#f6f7f9;color:#1d2330}
header{background:#1f3a5f;color:#fff;padding:12px 20px}
header h1{margin:0;font-size:20px} header small{opacity:.8}
main{padding:14px 20px}
nav a{margin-right:10px;color:#1f3a5f;text-decoration:none;font-weight:600}
nav a.on{background:#1f3a5f;color:#fff;padding:3px 8px;border-radius:4px}
.cards{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.card{background:#fff;border:1px solid #dde1e7;border-radius:6px;padding:8px 12px;min-width:150px}
.card b{display:block;font-size:20px}
.card.bad b{color:#b42318} .card.good b{color:#067647}
.panel{background:#fff;border:1px solid #dde1e7;border-radius:6px;padding:10px 14px;margin:12px 0}
.flash{background:#fffaeb;border:1px solid #fec84b;border-radius:6px;padding:10px 14px;margin:12px 0;white-space:pre-wrap}
.scroll{overflow-x:auto;background:#fff;border:1px solid #dde1e7;border-radius:6px}
table{border-collapse:collapse;font-size:11px}
th,td{border:1px solid #e4e7ec;padding:3px 4px;text-align:center;white-space:nowrap}
th{background:#f2f4f7;position:sticky;top:0}
td.name{text-align:left;min-width:150px;background:#fff;position:sticky;left:0}
td.wk,th.wk{background:#f9fafb} th.hol{background:#fee4e2}
.c-work{background:#d1fadf;font-weight:600}
.c-x{background:#b2ddff;font-weight:600}
.c-wo{background:#eaecf0;color:#475467}
.c-ab{background:#fecdca;color:#912018;font-weight:600}
.c-hol{background:#fef0c7;color:#93370d}
.c-sp{color:#98a2b3}
.c-fr{color:#d0d5dd}
.short{background:#fda29b;font-weight:700}
.ok{color:#067647}
.sev-M{color:#b42318;font-weight:600} .sev-P{color:#475467}
form.inline{display:inline-block;margin:6px 12px 6px 0}
input,select,button{font-size:13px;padding:4px 6px}
button{background:#1f3a5f;color:#fff;border:0;border-radius:4px;cursor:pointer;padding:5px 10px}
.legend span{display:inline-block;padding:2px 6px;margin:2px;border-radius:3px;font-size:11px}
"""


def _page(q, body_html: str, month: str, view: str) -> str:
    cfg = STATE["cfg"]
    tabs = ""
    for v, label in [("company", "Company"), ("pod", "Pod"), ("brand", "Brand"),
                     ("process", "Process"), ("employee", "Employee")]:
        params = {"month": month, "view": v}
        for k in ("pod", "brand", "proc", "emp"):
            if q.get(k):
                params[k] = q[k]
        cls = ' class="on"' if v == view else ""
        tabs += f'<a{cls} href="/roster?{esc(urlencode(params))}">{label}</a>'
    month_opts = "".join(
        f'<option value="{m}"{" selected" if m == month else ""}>{m}</option>' for m in MONTHS)
    pod_opts = "".join(f'<option value="{p}"{" selected" if q.get("pod") == p else ""}>'
                       f'{esc(d["name"])}</option>' for p, d in cfg.pods.items())
    brand_opts = "".join(f'<option value="{b}"{" selected" if q.get("brand") == b else ""}>'
                         f'{esc(d["name"])}</option>' for b, d in cfg.brands.items())
    emp_opts = "".join(f'<option value="{e}"{" selected" if q.get("emp") == e else ""}>'
                       f'{e} {esc(i["name"])}</option>' for e, i in sorted(cfg.employees.items()))
    proc_codes = sorted({p for _b, p in cfg.procs})
    proc_opts = "".join(f'<option value="{p}"{" selected" if q.get("proc") == p else ""}>{p}</option>'
                        for p in proc_codes)
    flash = STATE.get("flash", "")
    STATE["flash"] = ""
    flash_html = f'<div class="flash">{flash}</div>' if flash else ""
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Roster Management System</title><style>{CSS}</style></head><body>
<header><h1>Smart Roster Management System</h1>
<small>Datastraw assessment build · sample data is fictional</small></header>
<main>
<form method="get" action="/roster" class="inline">
 <label>Month <select name="month">{month_opts}</select></label>
 <input type="hidden" name="view" value="{esc(view)}">
 <label>Pod <select name="pod"><option value="">all</option>{pod_opts}</select></label>
 <label>Brand <select name="brand"><option value="">all</option>{brand_opts}</select></label>
 <label>Process <select name="proc"><option value="">all</option>{proc_opts}</select></label>
 <label>Employee <select name="emp"><option value="">all</option>{emp_opts}</select></label>
 <button type="submit">Apply</button>
</form>
<nav>{tabs}</nav>
{flash_html}
{body_html}
</main></body></html>"""


def render_roster(q) -> str:
    cfg = STATE["cfg"]
    month = q.get("month", DEFAULT_MONTH)
    if month not in MONTHS:
        month = DEFAULT_MONTH
    view = q.get("view", "company")
    r = roster_for(month)
    s = summary(cfg, r)
    emps = visible_employees(cfg, view, q)
    procs = visible_procs(cfg, view, q)

    cards = f"""<div class="cards">
 <div class="card good"><b>{s['coverage_pct']}%</b>coverage ({s['filled']}/{s['required']} slots)</div>
 <div class="card {'bad' if s['mandatory'] else 'good'}"><b>{s['mandatory']}</b>mandatory conflicts</div>
 <div class="card {'bad' if s['gaps'] else 'good'}"><b>{s['gaps']}</b>coverage gaps</div>
 <div class="card"><b>{s['comp_granted']} / {s['comp_pending']}</b>comp-offs auto-placed / pending</div>
 <div class="card"><b>{s['pref_off_hit_pct']}%</b>weekly offs on preferred day</div>
 <div class="card"><b>{s['working_min']}–{s['working_max']}</b>working days per person</div>
</div>"""

    head = "".join(
        f'<th class="{"hol" if d in cfg.holidays else ("wk" if d.weekday() >= 5 else "")}" '
        f'title="{esc(cfg.holidays.get(d, ""))}">{d.day}<br>{WEEKDAY_NAMES[d.weekday()]}</th>'
        for d in r.days)
    rows = []
    for e in emps:
        info = cfg.employees[e]
        per = s["per_employee"][e]
        cells = []
        for d in r.days:
            c = r.cells[(e, d)]
            if c.status == WORK:
                cls = "c-x" if c.role not in (None, "regular") else "c-work"
            else:
                cls = {WO: "c-wo", LEAVE: "c-ab", UNAVAIL: "c-ab", COMP: "c-ab",
                       "HOLIDAY": "c-hol", SPARE: "c-sp", FREE: "c-fr"}[c.status]
            title = f"{info['name']} · {d:%a %d %b} · {c.status}"
            if c.role and c.role != "regular":
                title += f" · {c.role}"
            cells.append(f'<td class="{cls}" title="{esc(title)}">{esc(cell_label(c))}</td>')
        rows.append(
            f'<tr><td class="name">{esc(info["name"])}<br><small>{e} · '
            f'{esc(cfg.pods[info["pod"]]["name"])}</small><br>'
            f'<small>work {per["working"]} · WO {per["weekly_offs"]} · spare {per["spare"]}'
            f'</small></td>{"".join(cells)}</tr>')

    cov_rows = []
    for (b, p) in procs:
        cells = []
        for d in r.days:
            cov = r.coverage.get((d, b, p))
            if not cov:
                cells.append('<td class="c-sp">–</td>')
                continue
            n = len(cov.assigned)
            cls = "short" if n < cov.required else "ok"
            cells.append(f'<td class="{cls}" title="{d:%d %b}: {n} of {cov.required}">'
                         f'{n}/{cov.required}</td>')
        cov_rows.append(f'<tr><td class="name">{esc(cfg.brands[b]["name"])} · <b>{p}</b>'
                        f'<br><small>{esc(cfg.pods[cfg.brands[b]["pod"]]["name"])}</small></td>'
                        f'{"".join(cells)}</tr>')

    issues = [i for i in r.issues if i.severity == "MANDATORY"]
    issue_rows = "".join(
        f'<tr><td class="sev-M">{esc(i.kind)}</td><td>{i.day:%d %b}</td>'
        f'<td>{esc(i.brand or "")} {esc(i.proc or "")}</td>'
        f'<td style="text-align:left;white-space:normal">{esc(i.message)}</td>'
        f'<td style="text-align:left;white-space:normal">{esc(i.suggestion)}</td></tr>'
        for i in issues[:80])
    issue_html = (f'<div class="panel"><b>Conflicts that need the operations manager ({len(issues)})</b>'
                  f'<div class="scroll"><table><tr><th>Type</th><th>Day</th><th>Brand / process</th>'
                  f'<th>What is wrong</th><th>Suggested action</th></tr>{issue_rows}</table></div>'
                  f'{"<p class=ok>No mandatory conflicts this month.</p>" if not issues else ""}</div>')

    emp_opts = "".join(f'<option value="{e}">{e} {esc(i["name"])}</option>'
                       for e, i in sorted(cfg.employees.items()))
    brand_proc_opts = "".join(f'<option value="{b}|{p}">{esc(cfg.brands[b]["name"])} · {p}</option>'
                              for (b, p) in cfg.procs)
    back = urlencode({"month": month, "view": view, **{k: q[k] for k in ("pod", "brand", "proc", "emp") if q.get(k)}})
    forms = f"""<div class="panel"><b>Change after the roster is published</b>
<form method="post" action="/absence" class="inline">
 <input type="hidden" name="back" value="{esc(back)}"><input type="hidden" name="month" value="{month}">
 <select name="emp">{emp_opts}</select>
 from <input type="date" name="start" value="{month}-01" min="{month}-01" required>
 to <input type="date" name="end" value="{month}-05" required>
 <select name="kind"><option value="UNAVAIL">Unavailable (sick / emergency)</option>
 <option value="LEAVE">Planned leave</option></select>
 <button type="submit">Apply and repair</button>
</form>
<form method="post" action="/edit" class="inline">
 <input type="hidden" name="back" value="{esc(back)}"><input type="hidden" name="month" value="{month}">
 <select name="emp">{emp_opts}</select>
 on <input type="date" name="day" value="{month}-01" required>
 set <select name="status"><option value="WORK">Working on</option><option value="WO">Weekly off</option>
 <option value="SPARE">Spare</option><option value="LEAVE">Leave</option>
 <option value="UNAVAIL">Unavailable</option><option value="COMP">Comp-off</option></select>
 <select name="target">{brand_proc_opts}</select>
 <button type="submit">Validate and save</button>
</form>
<form method="post" action="/regenerate" class="inline">
 <input type="hidden" name="back" value="{esc(back)}"><input type="hidden" name="month" value="{month}">
 <button type="submit">Regenerate whole month</button>
</form>
<a href="/export.csv?month={month}">Download CSV</a>
</div>"""

    legend = """<div class="legend panel"><span class="c-work">Brand·Process (regular)</span>
<span class="c-x">Brand·Process (backup / pulled / rebalanced / holiday / manual)</span>
<span class="c-wo">WO weekly off</span><span class="c-ab">LV leave · UA unavailable · CO comp-off</span>
<span class="c-hol">HOL public holiday</span><span class="c-sp">— spare (available, not needed)</span>
<span class="short">short coverage</span></div>"""

    body = f"""{cards}{forms}{legend}
<div class="scroll"><table><tr><th class="name" style="text-align:left">Employee</th>{head}</tr>
{''.join(rows)}</table></div>
<h3>Coverage by brand and process</h3>
<div class="scroll"><table><tr><th class="name" style="text-align:left">Brand · process</th>{head}</tr>
{''.join(cov_rows)}</table></div>
{issue_html}"""
    return _page(q, body, month, view)


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------
def _parse_date(text: str) -> date:
    return date.fromisoformat(text)


def do_absence(form) -> str:
    cfg = STATE["cfg"]
    month = form["month"]
    r = roster_for(month)
    start, end = _parse_date(form["start"]), _parse_date(form["end"])
    if end < start:
        start, end = end, start
    dates = [r.days[i] for i in range(len(r.days)) if start <= r.days[i] <= end]
    if not dates:
        return "Those dates are outside the selected month."
    res = apply_absence(cfg, r, form["emp"], dates, form["kind"])
    lines = [f"{cfg.name(form['emp'])} marked {form['kind']} on {len(dates)} day(s). "
             f"{len(res['changes'])} cell(s) changed; {res['resolved']} earlier conflict(s) resolved."]
    for c in res["changes"][:25]:
        lines.append(f"  {c['date']:%d %b}  {cfg.name(c['emp'])}: {c['before']} → {c['after']}")
    if res["new_issues"]:
        lines.append("Still open after repair (needs a manager decision):")
        for i in res["new_issues"][:10]:
            lines.append(f"  • {i.message}" + (f" — {i.suggestion}" if i.suggestion else ""))
    else:
        lines.append("Repair complete: no new mandatory conflicts.")
    return esc("\n".join(lines))


def do_edit(form) -> str:
    cfg = STATE["cfg"]
    r = roster_for(form["month"])
    d = _parse_date(form["day"])
    if d not in r.days:
        return "That date is outside the selected month."
    brand = proc = None
    if form["status"] == WORK:
        brand, proc = form["target"].split("|")
    ok, issues = set_cell(cfg, r, form["emp"], d, form["status"], brand, proc)
    if ok:
        return esc(f"Saved. {cfg.name(form['emp'])} on {d:%d %b} is now {form['status']}"
                   + (f" {brand}/{proc}" if brand else "") + ". No new mandatory conflicts.")
    lines = ["Rejected, the roster was left unchanged. Reasons:"]
    lines += [f"  • {i.message}" + (f" — {i.suggestion}" if i.suggestion else "") for i in issues]
    return esc("\n".join(lines))


def do_regenerate(form) -> str:
    month = form["month"]
    old = roster_for(month)
    before = _snapshot(old)
    STATE["rosters"][month] = generate(STATE["cfg"], month)
    changed = len(diff(before, _snapshot(STATE["rosters"][month])))
    return esc(f"Rebuilt {month} from scratch. {changed} cells differ from the previous roster. "
               "Use this only before publishing: local repair changes far fewer cells.")


# --------------------------------------------------------------------------
# HTTP plumbing
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body: str, ctype="text/html; charset=utf-8", headers=None):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location):
        self._send(303, "", headers={"Location": location})

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            return self._redirect(f"/roster?month={DEFAULT_MONTH}&view=company")
        if url.path == "/roster":
            month = q.get("month", DEFAULT_MONTH)
            if month not in MONTHS:
                month = DEFAULT_MONTH
                q["month"] = month
            return self._send(200, render_roster(q))
        if url.path == "/export.csv":
            return self._send(200, export_csv(q.get("month", DEFAULT_MONTH)),
                              "text/csv", {"Content-Disposition":
                                           f"attachment; filename=roster-{q.get('month', DEFAULT_MONTH)}.csv"})
        if url.path == "/api/summary":
            r = roster_for(q.get("month", DEFAULT_MONTH))
            s = summary(STATE["cfg"], r)
            s.pop("per_employee")
            return self._send(200, json.dumps(s, default=str), "application/json")
        return self._send(404, "Not found", "text/plain")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode("utf-8")).items()}
        back = form.pop("back", "")
        path = urlparse(self.path).path
        handlers = {"/absence": do_absence, "/edit": do_edit, "/regenerate": do_regenerate}
        if path in handlers:
            try:
                STATE["flash"] = handlers[path](form)
            except (KeyError, ValueError) as exc:
                STATE["flash"] = esc(f"Could not apply that change: {exc}")
        loc = "/roster?" + back if back else f"/roster?month={form.get('month', DEFAULT_MONTH)}"
        return self._redirect(loc)

    def log_message(self, fmt, *args):   # keep the console quiet
        pass


def export_csv(month: str) -> str:
    cfg = STATE["cfg"]
    r = roster_for(month)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["employee_id", "name", "pod"] + [d.isoformat() for d in r.days])
    for e in sorted(cfg.employees):
        info = cfg.employees[e]
        row = [e, info["name"], cfg.pods[info["pod"]]["name"]]
        for d in r.days:
            c = r.cells[(e, d)]
            row.append(f"{c.brand}/{c.proc}" if c.status == WORK else c.status)
        w.writerow(row)
    return buf.getvalue()


def make_server(port: int) -> HTTPServer:
    return HTTPServer(("0.0.0.0", port), Handler)


def main():
    port = int(os.environ.get("PORT", "8000"))
    server = make_server(port)
    print(f"Smart Roster running on http://localhost:{port}")
    server.serve_forever()
