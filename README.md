# Smart Roster Management System

A browser-based tool that plans, validates and repairs monthly rosters across brands, processes and pods. It is built to solve the scheduling problem itself: it finds coverage gaps, explains them, and repairs a roster after a change without rebuilding it.

Everything in the sample data is fictional.

---

## 1. Quick start

Requirements: Python 3.10 or newer. No packages to install.

```bash
python3 app.py                 # open http://localhost:8000
python3 -m unittest discover -s tests -v   # run the test suite
```

Deployed URL: https://smart-roster-management-p5cp.onrender.com

---

## 2. What is in the box

| File | Purpose |
|---|---|
| `rostersys/engine.py` | Scheduling engine: calendars, weekly offs, allocation tiers, validation, repair, manual edits |
| `rostersys/web.py` | Web interface (standard-library HTTP server), CSV export, JSON summary |
| `rostersys/sample_data.py` | Fictional sample company: 3 pods, 10 brands, 36 employees, holidays |
| `data/config.json` | The same company data as an editable JSON file, which is what the app loads |
| `tests/test_engine.py` | 21 tests: calendars, qualification, generation rules, repair, manual edits, randomized invariants |
| `app.py` | Entry point |
| `DEMO_SCRIPT.md` | Walkthrough for the demo video |
| `INTERVIEW_QA.md` | Preparation notes for the questions-and-answers round |

---

## 3. Requirements mapped to the build

| Brief requirement | Where it is met |
|---|---|
| 30+ employees, multiple brands, pods, processes | 36 employees, 10 brands, 3 pods, 16 brand-process pairs (see `data/config.json`) |
| ~80% single-resource brands, the rest with 2-3 people | 8 of 10 brands have one dedicated person; 2 have 2 and 3 |
| Shared processes and pool staff across brands | Pool staff are trained per process for all brands of their pod (`pool` field) |
| Pod leads | Each pod has a lead who is a last-resort backup |
| Different calendars per brand and per process | `365`, `DAILY_NO_HOL`, `SUN_HOL_OFF`; a process can override its brand's calendar (`OKL` CS is 365, its ACC is Sunday-off) |
| Minimum staffing, including weekday-specific | `min_staff` plus `weekday_min` (LUM CS needs 2 on Saturdays) |
| Weekly offs, public holidays, leave, comp-offs | Weekly offs are planned; holidays are rest unless a 365 process needs holiday duty (which earns a comp-off); leave and comp-off are absence kinds |
| Operating calendar separate from employee schedule | `operating()` decides whether demand exists; weekly offs decide whether a person can cover it |
| Mandatory constraints vs preferences | Validation issues are MANDATORY; preferred weekly-off day is a PREFERENCE that is measured, never enforced over coverage |
| Conflict detection before publishing | Every rule is validated; the Conflicts panel lists each issue with a suggested action |
| Views: company, pod, brand, process, employee | Tabs on the roster page, plus a filter bar |
| Edit assignments with validation | Manual edits are validated and rolled back if they create a mandatory conflict |
| Handle a change after generation | Mark someone unavailable or on leave; only affected days are repaired and a diff is shown |
| Config without code changes | Edit `data/config.json` and restart |
| Optional: regeneration, export, explanations | Full regeneration with churn count; CSV download; JSON summary at `/api/summary` |

---

## 4. How the system works

The engine runs in five stages for one month:

1. **Base status.** Each employee-day starts as LEAVE, UNAVAIL, COMP or HOLIDAY from the absence records, otherwise FREE.
2. **Demand.** For each brand-process whose calendar is open that day, the engine records the minimum staff needed.
3. **Weekly-off planning.** The hard rule is "no one works more than six days in a row". When seven free days would run together, one becomes a weekly off. The engine picks the day that leaves the tightest process with the most spare people (`_slack`), and breaks ties in favour of the employee's preferred weekday. Employees with the fewest qualifications choose first.
4. **Daily allocation.** Days are processed in order. Within a day, the most constrained demand (fewest free trained people relative to need) is filled first, through five tiers:
   - Tier 1, regular: trained for the process and available (FREE or SPARE).
   - Tier 2, backup: a colleague in the same pod who is marked `can_backup`.
   - Tier 3, holiday duty: trained staff on a public holiday. Earns a comp-off.
   - Tier 4, pulled from weekly off: earns a comp-off. Allowed only if a comp-off day can be placed so the six-day rule still holds.
   - Tier 5, rebalance: move a trained person from a demand that has more people than it needs.
   
   Within each tier, the least-loaded person is chosen first, which spreads the work fairly.
5. **Validation.** A separate checker reads the finished roster and re-tests every rule: coverage, qualification, double booking, cell-to-coverage consistency, absence conflicts, the six-day rule, and unplaced comp-offs. The generator does not decide whether the roster is valid; the checker does.

### Why the validator is separate
A roster is only trusted if something other than the thing that produced it checks it. That is why `validate()` is a standalone function that reads the roster and returns a list of issues. Manual edits and repairs call the same checker, so every change is judged by the same rules.

### Local repair versus full regeneration
- `apply_absence()` clears the affected person's cells on the affected days and refills only those demands with tiers 1 to 5. Everything else stays as it was, so the diff is small.
- Full regeneration is available but shows how many cells changed, which is the cost of rebuilding.

---

## 5. Data model

```
Pod ──< Brand ──< Process (code, min_staff, weekday_min?, calendar?)
 │
 └──< Employee (pod, skills = [BRAND:PROCESS], pool = [PROCESS codes],
                can_backup, pref_off, absences {date: kind})
Holiday (date, name)
```

- An employee is **qualified** for a brand-process if they have it as a dedicated skill, or if their pool includes that process and they are in the same pod.
- A **backup** is a same-pod employee with `can_backup` who is not qualified for that process.
- A **demand** is (date, brand, process, required). It exists only when the process's calendar is open.
- **Single-resource brands** are a single dedicated employee plus the pod pool. Their weekly off lands on a day when the brand is closed (Sunday for Sunday-off brands), so coverage holds without anyone pulled in.

---

## 6. Rules: mandatory versus preference

| Type | Rule | Enforced by |
|---|---|---|
| Mandatory | Required staffing met on every open day | Allocation tiers; `COVERAGE_GAP` |
| Mandatory | No more than 6 consecutive working days | Weekly-off planning; `TOO_MANY_CONSECUTIVE_DAYS` |
| Mandatory | Only trained (or backup-eligible) people on a demand | `NOT_QUALIFIED` |
| Mandatory | No double booking | `DOUBLE_BOOKING` |
| Mandatory | Nobody rostered during approved leave or unavailability | `ABSENCE_CONFLICT` |
| Mandatory | Every comp-off earned is placed within 6 days | `COMP_PENDING` |
| Preference | Weekly off on the preferred weekday | Used as a tie-breaker; reported as a percentage |
| Preference | Balanced workload across the team | Least-loaded-first; reported as min and max working days |

A preference never overrides coverage. In the sample months about 65 to 75 percent of weekly offs fall on the preferred day.

---

## 7. Handling changes

**Someone becomes unavailable.** Mark the person unavailable or on leave for a date range. The app removes them from the affected shifts, refills each gap through the tiers, and shows the diff: which cells changed, and which conflicts were resolved or are still open. Example from the sample data: Vikram Nair (HomeKraft, CS) is unavailable on 5 Jan. The pod lead, Kunal Desai, covers from his spare day, and nothing else changes.

**A manager edits a shift.** The edit is applied, validated, and rolled back with reasons if it creates a mandatory conflict. Example: putting Aarav Mehta on Lumora's NDR on a Sunday is rejected because the brand is closed. Putting a person on shift during their approved leave is rejected, and the leave is kept.

**Full regeneration.** Rebuilds the month. It is shown with the number of cells that changed so the manager can see the cost before publishing.

---

## 8. Answers to "Tell Us How You Think"

**1. How did you model employees, brands, processes, pods and their relationships?**
A pod has a lead and a set of employees. A brand belongs to one pod and has a calendar and one or more processes. A process has a code, a minimum staff level, optional weekday-specific minimums, and optionally its own calendar. An employee belongs to one pod and has dedicated skills (brand and process pairs), pool process codes that apply to every brand in the pod, a backup flag, and a preferred weekly-off weekday. Absences are stored per employee per date. Demand is derived, not stored: it is computed from the calendar and minimums for each date. This keeps the calendar (when demand exists) separate from the employee's schedule (when a person can work).

**2. How does your system generate a roster and determine whether it satisfies the constraints?**
It runs a staged greedy procedure described in section 4. Weekly offs are planned first so nobody works more than six days in a row. Each day is then allocated with the most constrained demand first, using the fallback tiers. Finally a separate validator checks every rule on the finished roster. A roster is valid when the validator reports no mandatory issues. If it does not, the issues are shown with a suggested action rather than being hidden. The stress tests confirm the validator catches what it should.

**3. How did you handle the difference between single-resource brands and brands with multiple employees?**
Single-resource brands are not treated as fragile. Their dedicated person is one tier, and the pod pool and backups are the next tiers. The weekly off of a single-resource brand is chosen to fall on a day when the brand is closed or least needed, which is why Sunday-off brands need no cover on Sundays. Multi-employee brands split work by process, and shared processes are filled by the least-loaded trained person, so the work is spread.

**4. What happens when an employee manages all processes for a brand but is unavailable on a required working day?**
The repair runs only on that day. The unavailable person's shifts are cleared and each of the brand's processes is refilled through the tiers. In the sample, Vikram Nair is unavailable on 5 January; the pod lead covers from a spare day. If no one is available, the system flags a coverage gap and states how many trained people exist, how many are working elsewhere, and how many are on leave, then lists options such as training a backup or changing the calendar. It never silently leaves the brand uncovered.

**5. How does your system handle conflicting requirements or insufficient staffing?**
Conflicts are classified and surfaced, not hidden. Insufficient staffing becomes a COVERAGE_GAP with a suggestion. Where a trained person is working on a process that has surplus staff, the rebalance tier moves them. Where a comp-off cannot be placed, COMP_PENDING is raised. The system has a clear priority: coverage and labour rules are mandatory, and preferences give way to them.

**6. Which parts did you automate and which did you leave under human control? Why?**
Automated: the calendar logic, weekly-off planning, allocation, comp-off placement, repair candidates, and validation. These are rule-based and repetitive, and a human making them by hand is where mistakes happen. Left to people: approving holiday duty and comp-offs beyond the automatic ones, choosing between suggested backups, changing client requirements such as calendars or minimums, and approving publication. These involve client commitments and interpretations of labour rules, which are business decisions. The system proposes, the manager decides.

**7. If the company doubled its team and brand count, what would you change?**
Move the configuration from JSON to a database with migrations and an admin screen for brands, processes, employees and assignments. Partition the scheduling by pod, since pods are almost independent except for cross-pod backups. Replace the greedy allocator with a constraint solver such as OR-Tools CP-SAT, using the same constraint definitions, to optimise globally and improve fairness. Generate rosters as background jobs and cache them. Add login and per-pod permissions.

**8. If you had one additional week, what would you improve first?**
First, a constraint-solver pass to guarantee the best achievable weekly-off distribution and fairness, since the greedy approach is good but not provably optimal. Second, an admin screen for editing brands, processes and assignments, so the operations manager never has to touch the JSON. Third, a comp-off balance ledger so holiday duty is tracked across months.

---

## 9. Assumptions

- Each month is planned on its own. The six-day rule is enforced within the month, and planning starts on day one without carrying over from the previous month.
- Public holidays are rest days for employees. A 365-day process on a holiday is covered by holiday duty, which earns a comp-off.
- A comp-off earned by working a holiday or being pulled from a weekly off must be given within six days.
- Leave and unplanned unavailability count as rest days.
- Pool staff are trained for their listed processes across every brand in their pod.
- Pod leads and designated staff are backup-eligible.
- Each employee has one preferred weekly-off weekday, which is a preference and not a rule.
- There is no monthly cap on working days beyond the six-day rule. Clients often have their own limits, which can be added as a rule.
- All names, brands, pods and holidays are fictional. The holiday list is illustrative.

---

## 10. Limitations and next steps

- **Greedy, not optimal.** The engine finds valid rosters and reports conflicts honestly, but it does not guarantee the best possible roster. A constraint solver (OR-Tools CP-SAT) would close that gap.
- **Fixed six-day comp window.** It is a deliberate, simple choice; the window could be configurable.
- **Weekly-off fairness is measured, not optimised.** Preferred-day hit rate is about 70 percent.
- **No login and in-memory state.** Changes are lost when the server restarts. A production build needs a database and authentication.
- **Configuration needs a restart.** There is no admin screen yet for brands or employees; the JSON file is the admin route. Shift-level edits are available in the app.
- **No undo for absences.** Removing a recorded absence is not implemented; a manual edit is the workaround.
- **No approval workflow or notifications.**
- **The HTTP server is single-threaded.** That is fine for a demo; production should run behind gunicorn or a framework.

---

## 11. Deployment

The app needs no build step and reads the `PORT` environment variable.

**Render (free tier):**
1. Push this folder to a GitHub repository.
2. On render.com, choose New, then Web Service, and connect the repository.
3. Runtime: Python. Build command: `echo no build step`. Start command: `python app.py`.
4. Deploy, then copy the URL into section 1 of this README.

Railway works the same way with `Procfile`. Free instances go to sleep when idle, so the first load may take around 30 seconds. Changes made in the app are kept in memory and are lost on restart; the README in section 10 explains why this is a known limitation.

---

## 12. Author

Dipesh Raghunath Pal. LinkedIn: linkedin.com/in/dipeshp7
