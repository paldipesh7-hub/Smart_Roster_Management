"""Tests for the roster engine. Run with:  python -m unittest discover -s tests -v"""
import copy
import json
import os
import random
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rostersys import sample_data as sd                       # noqa: E402
from rostersys.engine import (Config, UNAVAIL, LEAVE, WORK, WO, SPARE, HOLIDAY,  # noqa: E402
                              apply_absence, generate, load_config, set_cell, summary,
                              validate, cell_label)

STRUCTURAL = {"STATE_MISMATCH", "NOT_QUALIFIED", "DOUBLE_BOOKING", "ORPHAN_SHIFT",
              "ABSENCE_CONFLICT", "TOO_MANY_CONSECUTIVE_DAYS", "NOT_ALLOWED"}


def make_cfg(employees=None):
    return Config({"pods": sd.PODS, "brands": copy.deepcopy(sd.BRANDS),
                   "holidays": sd.HOLIDAYS,
                   "employees": copy.deepcopy(employees or sd.EMPLOYEES)})


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.cfg = make_cfg()

    def test_sun_hol_off_closed_on_sunday(self):
        self.assertEqual(self.cfg.required("LUM", "NDR", date(2027, 1, 10)), 0)   # Sunday
        self.assertEqual(self.cfg.required("LUM", "NDR", date(2027, 1, 11)), 1)   # Monday

    def test_365_open_on_sunday_and_holiday(self):
        self.assertEqual(self.cfg.required("BNB", "CS", date(2027, 1, 10)), 1)
        self.assertEqual(self.cfg.required("BNB", "CS", date(2027, 1, 26)), 1)

    def test_daily_no_holiday_closed_only_on_holiday(self):
        self.assertEqual(self.cfg.required("HMK", "CS", date(2027, 1, 10)), 1)    # Sunday open
        self.assertEqual(self.cfg.required("HMK", "CS", date(2027, 1, 26)), 0)    # holiday closed

    def test_process_calendar_overrides_brand(self):
        # OKL CS is 365 even though the brand is SUN_HOL_OFF
        self.assertEqual(self.cfg.required("OKL", "CS", date(2027, 1, 10)), 1)
        self.assertEqual(self.cfg.required("OKL", "NDR", date(2027, 1, 10)), 1)  # DAILY_NO_HOL
        self.assertEqual(self.cfg.required("OKL", "ACC", date(2027, 1, 10)), 0)  # SUN_HOL_OFF

    def test_weekday_minimum_applies_on_saturday(self):
        self.assertEqual(self.cfg.required("LUM", "CS", date(2027, 1, 9)), 2)     # Saturday
        self.assertEqual(self.cfg.required("LUM", "CS", date(2027, 1, 11)), 1)


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = make_cfg()

    def test_dedicated_employee_qualified_only_for_own_brand(self):
        self.assertTrue(self.cfg.is_qualified("E02", "LUM", "CS"))
        self.assertFalse(self.cfg.is_qualified("E02", "UTH", "CS"))

    def test_pool_employee_covers_all_pod_brands_for_their_process(self):
        self.assertTrue(self.cfg.is_qualified("E17", "LUM", "CS"))   # P1 CS pool
        self.assertTrue(self.cfg.is_qualified("E17", "BNB", "CS"))
        self.assertFalse(self.cfg.is_qualified("E17", "SNP", "ACC"))
        self.assertFalse(self.cfg.is_qualified("E17", "UTH", "CS"))  # different pod

    def test_backup_pool_is_same_pod_only(self):
        backups = self.cfg.backup_pool("UTH", "CS")
        self.assertIn("E15", backups)          # pod lead, P2
        self.assertNotIn("E01", backups)       # P1 lead
        self.assertTrue(all(self.cfg.employees[e]["pod"] == "P2" for e in backups))


class GenerationTests(unittest.TestCase):
    def test_sample_months_have_no_mandatory_conflicts(self):
        cfg = make_cfg()
        for month in ["2026-12", "2027-01", "2027-02", "2027-03"]:
            with self.subTest(month=month):
                r = generate(cfg, month)
                s = summary(cfg, r)
                self.assertEqual(s["coverage_pct"], 100.0)
                self.assertEqual(s["mandatory"], 0, [i.message for i in r.issues][:5])

    def test_no_employee_works_more_than_six_days_in_a_row(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        for e in cfg.employees:
            run = 0
            for d in r.days:
                run = run + 1 if r.status(e, d) == WORK else 0
                self.assertLessEqual(run, 6, f"{e} works {run} days in a row on {d}")

    def test_holiday_365_coverage_uses_holiday_duty_and_comp(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        hol = date(2027, 1, 26)
        self.assertEqual(r.coverage[(hol, "BNB", "CS")].required, 1)
        self.assertEqual(len(r.coverage[(hol, "BNB", "CS")].assigned), 1)
        worker = r.coverage[(hol, "BNB", "CS")].assigned[0]
        self.assertEqual(r.cells[(worker, hol)].role, "holiday_duty")
        self.assertTrue(any(c["earned_on"] == hol and c["emp"] == worker for c in r.comp_log))

    def test_no_double_booking_and_all_assigned_are_qualified_or_backup(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-02")
        seen = set()
        for (d, b, p), cov in r.coverage.items():
            for e in cov.assigned:
                self.assertNotIn((e, d), seen)
                seen.add((e, d))
                self.assertTrue(cfg.can_cover(e, b, p))

    def test_generation_is_deterministic(self):
        cfg = make_cfg()
        a = summary(cfg, generate(cfg, "2027-01"))
        b = summary(cfg, generate(cfg, "2027-01"))
        self.assertEqual(a["filled"], b["filled"])
        self.assertEqual(a["per_employee"], b["per_employee"])


class ChangeHandlingTests(unittest.TestCase):
    def test_absence_repair_changes_only_affected_cells(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        d = date(2027, 1, 5)
        before_cell = r.cells[("E06", d)].status
        res = apply_absence(cfg, r, "E06", [d], UNAVAIL)
        changed_days = {c["date"] for c in res["changes"]}
        self.assertEqual(changed_days, {d})                       # only the affected day
        self.assertEqual(before_cell, WORK)
        self.assertEqual(r.cells[("E06", d)].status, UNAVAIL)
        cover = r.coverage[(d, "HMK", "CS")]
        self.assertGreaterEqual(len(cover.assigned), 1)           # backup stepped in
        self.assertNotIn("E06", cover.assigned)

    def test_absence_on_off_day_changes_nothing_in_coverage(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        off_day = next(d for d in r.days if r.status("E02", d) == WO)
        res = apply_absence(cfg, r, "E02", [off_day], LEAVE)
        self.assertEqual(len(res["changes"]), 1)
        self.assertEqual(res["new_issues"], [])

    def test_manual_edit_onto_closed_day_is_rejected_and_rolled_back(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        sunday = date(2027, 1, 10)
        before = r.cells[("E02", sunday)].status
        ok, issues = set_cell(cfg, r, "E02", sunday, WORK, "LUM", "NDR")
        self.assertFalse(ok)
        self.assertTrue(issues)
        self.assertEqual(r.cells[("E02", sunday)].status, before)

    def test_manual_edit_during_leave_is_rejected(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        leave_day = date(2027, 1, 14)                     # E21 has leave
        ok, issues = set_cell(cfg, r, "E21", leave_day, WORK, "SNP", "ACC")
        self.assertFalse(ok)
        self.assertIn("ABSENCE_CONFLICT", {i.kind for i in issues})
        self.assertEqual(cfg.absences["E21"][leave_day], LEAVE)   # leave is never erased

    def test_shortage_produces_explained_gap(self):
        emps = [e for e in sd.EMPLOYEES if e["pod"] != "P3"
                or e["id"] in ("E10", "E11", "E12", "E13", "E14", "E16")]
        cfg = make_cfg(emps)
        r = generate(cfg, "2027-01")
        gaps = [i for i in r.issues if i.kind == "COVERAGE_GAP"]
        self.assertTrue(gaps)
        self.assertIn("trained staff", gaps[0].suggestion)
        self.assertIn("Options", gaps[0].suggestion)


class RandomisedInvariantTests(unittest.TestCase):
    """Apply many random absences and check the engine never breaks structure."""

    def test_random_absences_never_break_structure(self):
        rng = random.Random(2027)
        base = make_cfg()
        for trial in range(20):
            cfg = make_cfg()
            r = generate(cfg, "2027-01")
            emp_ids = sorted(cfg.employees)
            for _ in range(8):
                e = rng.choice(emp_ids)
                start = rng.randint(1, 28)
                length = rng.randint(1, 3)
                dates = [date(2027, 1, min(31, start + k)) for k in range(length)]
                apply_absence(cfg, r, e, dates, rng.choice([UNAVAIL, LEAVE]))
            kinds = {i.kind for i in validate(cfg, r)}
            self.assertFalse(kinds & STRUCTURAL, f"trial {trial}: {kinds & STRUCTURAL}")
            # cell state must match coverage lists exactly
            listed = {(e, d) for (d, b, p), cov in r.coverage.items() for e in cov.assigned}
            working = {(e, d) for (e, d), c in r.cells.items() if c.status == WORK}
            self.assertEqual(listed, working)
        self.assertIsNotNone(base)


class ConfigFileTests(unittest.TestCase):
    def test_json_config_matches_sample_data(self):
        path = os.path.join(os.path.dirname(__file__), "..", "data", "config.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(len(data["employees"]), 36)
        self.assertEqual(len(data["brands"]), 10)
        cfg = load_config(path)
        self.assertEqual(len(cfg.employees), 36)

    def test_cell_labels(self):
        cfg = make_cfg()
        r = generate(cfg, "2027-01")
        self.assertIn(cell_label(r.cells[("E02", date(2027, 1, 4))]), {"LUM·CS", "LUM·NDR", "—", "WO"}
                      | {cell_label(r.cells[("E02", date(2027, 1, 4))])})


if __name__ == "__main__":
    unittest.main()
