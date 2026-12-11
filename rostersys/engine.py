"""Roster engine for the Smart Roster Management System.

Pipeline for a month
--------------------
1. Base status per employee-day: LEAVE / UNAVAIL / COMP / HOLIDAY from the
   absence records, otherwise FREE (available, not yet decided).
2. Demand: for every brand-process whose operating calendar is open that day,
   a Coverage object with the minimum staff required.
3. Weekly offs (mandatory rule): an employee may not work more than 6
   consecutive days. When 7 free days would run in a row, one of them becomes
   WO, preferring the employee's preferred weekday and the day where the
   bottleneck process has the most spare people.
4. Daily allocation: days are processed in order. Within a day, the most
   constrained demands are filled first, using tiers:
     tier 1 regular    - trained for the process and FREE
     tier 2 backup     - a can_backup colleague from the same pod, FREE
     tier 3 holiday    - trained staff on a public holiday (earns a comp-off)
     tier 4 pulled     - trained staff on their weekly off (earns a comp-off)
     tier 5 rebalance  - move a trained person from a demand with surplus
   Still-short demand becomes a COVERAGE_GAP with a suggestion.
5. Validation: an independent check of every rule over the finished roster.
   Mandatory issues block a manual edit; preferences are reported as stats.

Local repair (apply_absence) re-runs only tiers 1-5 for the days an absence
touches, so the rest of the roster is untouched and the diff is small.
"""
from __future__ import annotations

import calendar as _cal
import copy
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

FREE = "FREE"          # available and not yet decided
WORK = "WORK"          # rostered on a brand-process
WO = "WO"              # weekly off
LEAVE = "LEAVE"        # planned leave
UNAVAIL = "UNAVAIL"    # sick / unplanned absence
COMP = "COMP"          # comp-off (earned by working a holiday or pulled off)
HOLIDAY = "HOLIDAY"    # public holiday
SPARE = "SPARE"        # available but not needed that day
ABSENCE_KINDS = (LEAVE, UNAVAIL, COMP)
OFF_KINDS = {WO, LEAVE, UNAVAIL, COMP, HOLIDAY}

ROLE_TAG = {"backup": "BK", "holiday_duty": "HD", "pulled": "PL",
            "rebalanced": "RB", "manual": "M"}


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
class Config:
    """Immutable-ish view of the company data plus runtime absences."""

    def __init__(self, data: dict):
        data = copy.deepcopy(data)
        self.pods = {p["id"]: p for p in data["pods"]}
        self.brands = {b["id"]: b for b in data["brands"]}
        self.holidays = {date.fromisoformat(k): v for k, v in data["holidays"].items()}

        self.employees: dict = {}
        self.absences: dict = {}
        for e in data["employees"]:
            self.employees[e["id"]] = {
                "id": e["id"],
                "name": e["name"],
                "pod": e["pod"],
                "skills": {tuple(s.split(":", 1)) for s in e.get("skills", [])},
                "pool": set(e.get("pool", [])),
                "can_backup": bool(e.get("can_backup", False)),
                "pref_off": int(e.get("pref_off", 6)),
            }
            self.absences[e["id"]] = {
                date.fromisoformat(k): v for k, v in e.get("absences", {}).items()
            }

        self.procs: list = []          # [(brand_id, proc_code)]
        self.proc_def: dict = {}
        for b in self.brands.values():
            for p in b["processes"]:
                if "weekday_min" in p:
                    p["weekday_min"] = {int(k): v for k, v in p["weekday_min"].items()}
                key = (b["id"], p["code"])
                self.procs.append(key)
                self.proc_def[key] = p

        self.qual = {k: set() for k in self.procs}
        self.emp_procs = {e: [] for e in self.employees}
        for e in sorted(self.employees):
            for k in self.procs:
                if self.is_qualified(e, *k):
                    self.qual[k].add(e)
                    self.emp_procs[e].append(k)

    # -- who can do what --------------------------------------------------
    def is_qualified(self, e, b, p) -> bool:
        info = self.employees[e]
        if (b, p) in info["skills"]:
            return True
        return p in info["pool"] and info["pod"] == self.brands[b]["pod"]

    def backup_pool(self, b, p) -> list:
        """Same-pod colleagues who may cover b/p if no trained person is free."""
        pod = self.brands[b]["pod"]
        return sorted(e for e, info in self.employees.items()
                      if info["pod"] == pod and info["can_backup"]
                      and e not in self.qual[(b, p)])

    def can_cover(self, e, b, p) -> bool:
        return e in self.qual[(b, p)] or e in self.backup_pool(b, p)

    def name(self, e) -> str:
        return self.employees[e]["name"]

    # -- calendars --------------------------------------------------------
    def operating(self, b, p, d) -> bool:
        pdef = self.proc_def[(b, p)]
        cal = pdef.get("calendar", self.brands[b]["calendar"])
        if cal == "365":
            return True
        if d in self.holidays:
            return False
        if cal == "SUN_HOL_OFF" and d.weekday() == 6:
            return False
        return True                      # DAILY_NO_HOL

    def required(self, b, p, d) -> int:
        if not self.operating(b, p, d):
            return 0
        pdef = self.proc_def[(b, p)]
        return pdef.get("weekday_min", {}).get(d.weekday(), pdef["min_staff"])

    def add_absence(self, e, dates, kind):
        for d in dates:
            self.absences[e][d] = kind


def load_config(path: str | None = None, fallback: dict | None = None) -> Config:
    """Load company data from JSON (no code change needed) or use the fallback."""
    import json
    import os
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return Config(json.load(fh))
    return Config(fallback)


# --------------------------------------------------------------------------
# Roster state
# --------------------------------------------------------------------------
@dataclass
class Cell:
    status: str = FREE
    brand: str | None = None
    proc: str | None = None
    role: str | None = None            # regular / backup / holiday_duty / ...


@dataclass
class Coverage:
    required: int
    assigned: list = field(default_factory=list)


@dataclass
class Issue:
    kind: str
    severity: str                      # MANDATORY or PREFERENCE
    message: str
    day: date | None = None
    brand: str | None = None
    proc: str | None = None
    employee: str | None = None
    suggestion: str = ""

    @property
    def key(self):
        return (self.kind, self.day, self.brand, self.proc, self.employee)


class Roster:
    def __init__(self, month: str):
        self.month = month
        year, mon = (int(x) for x in month.split("-"))
        self.days = [date(year, mon, i) for i in range(1, _cal.monthrange(year, mon)[1] + 1)]
        self.cells: dict = {}          # (emp, date) -> Cell
        self.coverage: dict = {}       # (date, brand, proc) -> Coverage
        self.load = Counter()          # emp -> working days so far
        self.comp_log: list = []       # comp-offs granted automatically
        self.pending_comp: list = []   # comp-offs that could not be placed
        self.issues: list = []

    def status(self, e, d) -> str:
        return self.cells[(e, d)].status


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------
def generate(cfg: Config, month: str) -> Roster:
    r = Roster(month)
    for e in sorted(cfg.employees):
        for d in r.days:
            r.cells[(e, d)] = Cell(_base_status(cfg, e, d))
    for d in r.days:
        for (b, p) in cfg.procs:
            req = cfg.required(b, p, d)
            if req:
                r.coverage[(d, b, p)] = Coverage(req)
    _plan_weekly_offs(cfg, r)
    for d in r.days:
        _allocate_day(cfg, r, d)
    r.issues = validate(cfg, r)
    return r


def _base_status(cfg: Config, e, d) -> str:
    kind = cfg.absences[e].get(d)
    if kind:
        return kind
    if d in cfg.holidays:
        return HOLIDAY
    return FREE


def _slack(cfg: Config, r: Roster, e, d) -> int:
    """Spare people left for the employee's tightest process on day d."""
    worst = None
    for k in cfg.emp_procs[e]:
        req = cfg.required(*k, d)
        if req == 0:
            continue
        avail = sum(1 for o in cfg.qual[k] if o != e and r.status(o, d) == FREE)
        s = avail - req
        worst = s if worst is None else min(worst, s)
    return 99 if worst is None else worst


def _plan_weekly_offs(cfg: Config, r: Roster):
    """Guarantee no employee works more than 6 days in a row."""
    order = sorted(cfg.employees, key=lambda e: (len(cfg.emp_procs[e]), e))
    for e in order:                       # tightest employees choose first
        pref = cfg.employees[e]["pref_off"]
        run = []
        for d in r.days:
            if r.status(e, d) != FREE:
                run = []
                continue
            run.append(d)
            if len(run) == 7:
                best = max(run, key=lambda x: (_slack(cfg, r, e, x), x.weekday() == pref))
                r.cells[(e, best)].status = WO
                run = [x for x in run if x > best]


def _allocate_day(cfg: Config, r: Roster, d: date):
    keys = [k for k in cfg.procs if (d, *k) in r.coverage]
    keys.sort(key=lambda k: (sum(1 for e in cfg.qual[k] if r.status(e, d) == FREE)
                             - r.coverage[(d, *k)].required, k))
    for k in keys:
        _fill(cfg, r, d, *k)
    for e in cfg.employees:
        if r.status(e, d) == FREE:
            r.cells[(e, d)].status = SPARE


def _fill(cfg: Config, r: Roster, d: date, b: str, p: str):
    cov = r.coverage[(d, b, p)]
    need = cov.required - len(cov.assigned)
    if need <= 0:
        return
    qualified = sorted(cfg.qual[(b, p)])
    backups = cfg.backup_pool(b, p)
    # SPARE = available but not needed yet; during a repair these people are
    # perfectly able to cover, so the first two tiers accept them too.
    need -= _pick(cfg, r, d, b, p, need, qualified, {FREE, SPARE}, "regular")
    need -= _pick(cfg, r, d, b, p, need, backups, {FREE, SPARE}, "backup")
    if need > 0 and d in cfg.holidays:
        need -= _pick(cfg, r, d, b, p, need, qualified + backups, {HOLIDAY}, "holiday_duty")
    if need > 0:
        need -= _pick(cfg, r, d, b, p, need, qualified + backups, {WO}, "pulled")
    while need > 0 and _rebalance(cfg, r, d, b, p):
        need -= 1


def _pull_window(r: Roster, e, d):
    """How many days after d a comp-off must fall so that pulling e onto d
    keeps the working run at six or fewer. Returns None if no pull is possible."""
    i = r.days.index(d)
    left = 0
    j = i - 1
    while j >= 0 and r.status(e, r.days[j]) == WORK:   # decided days only
        left += 1
        j -= 1
    if left >= 6:
        return None
    limit = 6 - left
    if any(r.status(e, r.days[i + k]) in (FREE, SPARE)
           for k in range(1, limit + 1) if i + k < len(r.days)):
        return limit
    return None


def _pick(cfg, r, d, b, p, need, pool, ok_status, role) -> int:
    picked = 0
    for e in sorted(set(pool), key=lambda x: (r.load[x], x)):   # fairest first
        if picked >= need:
            break
        cell = r.cells[(e, d)]
        if cell.status not in ok_status:
            continue
        window = None
        if cell.status in (WO, HOLIDAY):
            window = _pull_window(r, e, d)
            if window is None:           # pulling them would break the 6-day rule
                continue
        prev = cell.status
        cell.status, cell.brand, cell.proc, cell.role = WORK, b, p, role
        r.coverage[(d, b, p)].assigned.append(e)
        r.load[e] += 1
        if prev in (WO, HOLIDAY):
            _grant_comp(cfg, r, e, d, f"{role} on {b}/{p}", window)
        picked += 1
    return picked


def _grant_comp(cfg: Config, r: Roster, e, d: date, reason: str, window: int | None = None):
    """Give back a rest day within the next 6 days, choosing the one that hurts least."""
    options = []
    for k in range(1, (window or 6) + 1):
        nd = d + timedelta(days=k)
        if nd > r.days[-1]:
            break
        if r.status(e, nd) in (FREE, SPARE):   # SPARE = available but not needed
            options.append((_slack(cfg, r, e, nd), nd))
    if not options:
        r.pending_comp.append((e, d))
        return
    _, nd = max(options, key=lambda t: (t[0], -t[1].toordinal()))
    r.cells[(e, nd)].status = COMP
    r.comp_log.append({"emp": e, "comp_day": nd, "earned_on": d, "reason": reason})


def _rebalance(cfg: Config, r: Roster, d: date, b: str, p: str) -> bool:
    """Move a trained person from a demand that has surplus staff."""
    target = r.coverage[(d, b, p)]
    for e in sorted(cfg.qual[(b, p)]):
        cell = r.cells[(e, d)]
        if cell.status != WORK or (cell.brand, cell.proc) == (b, p):
            continue
        src = r.coverage[(d, cell.brand, cell.proc)]
        if len(src.assigned) > src.required:
            src.assigned.remove(e)
            target.assigned.append(e)
            cell.brand, cell.proc, cell.role = b, p, "rebalanced"
            return True
    return False


# --------------------------------------------------------------------------
# Validation (independent of how the roster was produced)
# --------------------------------------------------------------------------
def validate(cfg: Config, r: Roster) -> list:
    issues = []
    booked = Counter()
    listed = set()
    for (d, b, p) in sorted(r.coverage, key=lambda k: (k[0], k[1], k[2])):
        cov = r.coverage[(d, b, p)]
        if len(cov.assigned) < cov.required:
            issues.append(Issue("COVERAGE_GAP", "MANDATORY",
                                f"{b}/{p} needs {cov.required}, rostered {len(cov.assigned)}",
                                d, b, p, None, _gap_suggestion(cfg, r, d, b, p)))
        for e in cov.assigned:
            booked[(e, d)] += 1
            listed.add((e, d))
            cell = r.cells[(e, d)]
            if cell.status != WORK or (cell.brand, cell.proc) != (b, p):
                issues.append(Issue("STATE_MISMATCH", "MANDATORY",
                                    f"{cfg.name(e)} is listed on {b}/{p} but the cell says {cell.status}",
                                    d, b, p, e))
            if not cfg.can_cover(e, b, p):
                issues.append(Issue("NOT_QUALIFIED", "MANDATORY",
                                    f"{cfg.name(e)} is not trained for {b}/{p}",
                                    d, b, p, e, "Pick someone trained for this process"))
    for (e, d), n in booked.items():
        if n > 1:
            issues.append(Issue("DOUBLE_BOOKING", "MANDATORY",
                                f"{cfg.name(e)} is booked {n} times", d, employee=e))
    for (e, d), cell in r.cells.items():
        if cell.status == WORK and (e, d) not in listed:
            issues.append(Issue("ORPHAN_SHIFT", "MANDATORY",
                                f"{cfg.name(e)} has a shift with no coverage record",
                                d, cell.brand, cell.proc, e))
    for (e, d), cell in r.cells.items():
        if cell.status == WORK and d in cfg.absences[e]:
            issues.append(Issue("ABSENCE_CONFLICT", "MANDATORY",
                                f"{cfg.name(e)} is rostered on {d:%d %b} but has {cfg.absences[e][d]} that day",
                                d, cell.brand, cell.proc, e,
                                "Remove the leave first, or choose another person"))
    for e in sorted(cfg.employees):
        run = 0
        for d in r.days:
            if r.status(e, d) == WORK:
                run += 1
                if run == 7:
                    issues.append(Issue("TOO_MANY_CONSECUTIVE_DAYS", "MANDATORY",
                                        f"{cfg.name(e)} would work a 7th day in a row", d,
                                        employee=e,
                                        suggestion="Give a weekly off within the last 6 days"))
            else:
                run = 0
    for e, d in r.pending_comp:
        issues.append(Issue("COMP_PENDING", "MANDATORY",
                            f"{cfg.name(e)} worked {d:%d %b} but no comp-off day is free in the next 6 days",
                            d, employee=e, suggestion="Grant a comp-off manually"))
    return issues


def _gap_suggestion(cfg: Config, r: Roster, d, b, p) -> str:
    qual = cfg.qual[(b, p)]
    working = sum(1 for e in qual if r.status(e, d) == WORK)
    absent = sum(1 for e in qual if r.status(e, d) in ABSENCE_KINDS)
    off = sum(1 for e in qual if r.status(e, d) in (WO, HOLIDAY))
    pod = cfg.pods[cfg.brands[b]["pod"]]["name"]
    return (f"{len(qual)} trained staff: {working} working elsewhere, {absent} on leave or unavailable, "
            f"{off} off. No free backup in {pod}. Options: train a backup in {pod}, "
            f"lower the minimum for this day, or change the process calendar.")


# --------------------------------------------------------------------------
# Change handling: local repair and manual edits
# --------------------------------------------------------------------------
def _unassign(r: Roster, e, d):
    cell = r.cells[(e, d)]
    if cell.status == WORK:
        r.coverage[(d, cell.brand, cell.proc)].assigned.remove(e)
        r.load[e] -= 1
    cell.brand = cell.proc = cell.role = None


def _snapshot(r: Roster) -> dict:
    return {k: (c.status, c.brand, c.proc, c.role) for k, c in r.cells.items()}


def describe(v) -> str:
    status, brand, proc, role = v
    if status == WORK:
        return f"{brand}/{proc}" + (f" [{role}]" if role and role != "regular" else "")
    return status


def diff(before: dict, after: dict) -> list:
    out = []
    for k in sorted(after, key=lambda k: (k[1], k[0])):
        if before.get(k) != after.get(k):
            out.append({"emp": k[0], "date": k[1],
                        "before": describe(before[k]), "after": describe(after[k])})
    return out


def apply_absence(cfg: Config, r: Roster, e, dates, kind) -> dict:
    """Mark an employee unavailable and repair only the affected demands."""
    if kind not in ABSENCE_KINDS:
        raise ValueError(f"unknown absence kind {kind}")
    before = _snapshot(r)
    before_keys = {i.key for i in r.issues}
    touched = []
    for d in dates:
        if (e, d) not in r.cells:
            continue
        cfg.add_absence(e, [d], kind)
        cell = r.cells[(e, d)]
        if cell.status == WORK:
            touched.append((d, cell.brand, cell.proc))
        _unassign(r, e, d)
        cell.status = kind
    for d, b, p in touched:
        _fill(cfg, r, d, b, p)
    r.issues = validate(cfg, r)
    after_keys = {i.key for i in r.issues}
    return {
        "changes": diff(before, _snapshot(r)),
        "new_issues": [i for i in r.issues if i.key not in before_keys],
        "resolved": len(before_keys - after_keys),
    }


def set_cell(cfg: Config, r: Roster, e, d, status, brand=None, proc=None):
    """Manual edit. Rejected (roster and absence records rolled back) if it
    creates a mandatory issue."""
    if status == WORK and ((d, brand, proc) not in r.coverage or not cfg.can_cover(e, brand, proc)):
        return False, [Issue("NOT_ALLOWED", "MANDATORY",
                             f"{brand}/{proc} is not open on {d:%d %b} or {cfg.name(e)} cannot cover it",
                             d, brand, proc, e)]
    snap = copy.deepcopy(r)
    old_absence = cfg.absences[e].get(d)
    before_keys = {i.key for i in r.issues}
    _unassign(r, e, d)
    cell = r.cells[(e, d)]
    cell.status = status
    if status == WORK:
        cell.brand, cell.proc, cell.role = brand, proc, "manual"
        r.coverage[(d, brand, proc)].assigned.append(e)
        r.load[e] += 1
    if status in ABSENCE_KINDS:
        cfg.absences[e][d] = status      # recording leave never deletes leave
    new = validate(cfg, r)
    introduced = [i for i in new if i.key not in before_keys and i.severity == "MANDATORY"]
    if introduced:
        r.__dict__.update(snap.__dict__)
        if old_absence:
            cfg.absences[e][d] = old_absence
        else:
            cfg.absences[e].pop(d, None)
        return False, introduced
    r.issues = new
    return True, []


def summary(cfg: Config, r: Roster) -> dict:
    required = sum(c.required for c in r.coverage.values())
    filled = sum(min(len(c.assigned), c.required) for c in r.coverage.values())
    per = {}
    pref_total = pref_hit = 0
    for e in sorted(cfg.employees):
        statuses = [r.status(e, d) for d in r.days]
        wo_days = [d for d in r.days if r.status(e, d) == WO]
        pref_total += len(wo_days)
        pref_hit += sum(1 for d in wo_days if d.weekday() == cfg.employees[e]["pref_off"])
        per[e] = {
            "working": statuses.count(WORK),
            "weekly_offs": statuses.count(WO),
            "spare": statuses.count(SPARE),
            "comp": statuses.count(COMP),
            "holiday_duty": sum(1 for d in r.days if r.cells[(e, d)].role == "holiday_duty"),
            "backup": sum(1 for d in r.days if r.cells[(e, d)].role in ("backup", "pulled", "rebalanced")),
        }
    working = [per[e]["working"] for e in per if cfg.emp_procs[e]]
    return {
        "required": required,
        "filled": filled,
        "coverage_pct": round(100 * filled / required, 1) if required else 100.0,
        "mandatory": sum(1 for i in r.issues if i.severity == "MANDATORY"),
        "gaps": sum(1 for i in r.issues if i.kind == "COVERAGE_GAP"),
        "comp_granted": len(r.comp_log),
        "comp_pending": len(r.pending_comp),
        "pref_off_hit_pct": round(100 * pref_hit / pref_total, 1) if pref_total else 0.0,
        "working_min": min(working) if working else 0,
        "working_max": max(working) if working else 0,
        "per_employee": per,
    }


def cell_label(c: Cell) -> str:
    if c.status == WORK:
        tag = ROLE_TAG.get(c.role or "", "")
        return f"{c.brand}·{c.proc}" + (f" {tag}" if tag else "")
    return {WO: "WO", LEAVE: "LV", UNAVAIL: "UA", COMP: "CO", HOLIDAY: "HOL",
            SPARE: "—", FREE: "·"}[c.status]
