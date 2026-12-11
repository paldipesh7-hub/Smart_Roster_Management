# Demo Video Script (3 to 5 minutes)

Record your screen with a voice-over (Loom or similar). Keep the browser at full width. Have the app open on the January 2027 company view before you start, with no flash messages showing.

---

**0:00 to 0:25. Introduction**
"This is my Smart Roster Management System. It plans monthly rosters for a team of 36 people across 10 D2C brands and 3 pods. It does three things: it generates a roster that covers every brand-process on every day it must operate, it validates that roster against all the rules, and it repairs the roster when something changes."

**0:25 to 0:55. The sample company**
Open the README or `data/config.json` briefly.
"Eight of the ten brands have one dedicated person, which matches the 80 percent in the brief. The other two have two and three people. Pool staff cover a process across all brands in their pod, so one person can work for several brands. Calendars differ: some processes are open 365 days, some every day except holidays, and some closed on Sundays and holidays."

**0:55 to 1:35. Company-wide roster and coverage**
Show the company view for January 2027.
"Each row is a person, each column a day. The coloured cells show who is working, and the code shows the brand and process. WO is a weekly off, LV leave, UA unavailable, CO comp-off, HOL a public holiday, and a dash is a spare day. The coverage table below shows, for every brand-process, the number of people rostered against the number required. Green means covered, red means short. Here it is 100 percent covered with no mandatory conflicts."

**1:35 to 2:05. Different brand schedules**
Click the Brand tab, pick Urban Threads (UTH).
"Urban Threads has Customer Support and Retention, both closed on Sundays and holidays. Only the two people trained for those processes appear, and Sundays show no demand. Now look at Oakline Furniture: Customer Support runs 365 days, so the coverage line for Oakline CS includes Sundays and 26 January."

**2:05 to 2:35. Holiday duty and comp-offs**
Open the Process tab for OKL / CS, or point at the 26 January column.
"On Republic Day, a 365-day process still needs someone. The system uses holiday duty, rotating the least-loaded person, and automatically gives them a comp-off within six days. That comp-off is shown as CO on the roster."

**2:35 to 3:20. A change after the roster is built**
Scroll to "Change after the roster is published". Select Vikram Nair, Unavailable, from 5 January to 5 January, and click Apply and repair.
"Vikram is the only person trained for HomeKraft's Customer Support, which is open daily. He is suddenly unavailable. The system clears his shift and refills only that day. The result panel shows the change: Kunal Desai, the pod lead, moves from a spare day to cover HomeKraft as a backup. It reports no new mandatory conflicts. Nothing else on the roster was touched."

**3:20 to 3:55. Manual edits are validated**
Try a manual edit: Aarav Mehta, 10 January, Working on Lumora Skincare · NDR.
"10 January is a Sunday, and Lumora is closed on Sundays. The system rejects the change, explains why, and leaves the roster unchanged. Next, try placing someone on shift during their approved leave. That is also rejected, and the leave record is kept."

**3:55 to 4:25. Conflicts that need a decision**
Point at the Conflicts panel. If it shows items, explain one. If it is empty, say so, and open the coverage-gap example by briefly showing the stress scenario you have prepared, or explain it with the README example.
"When a conflict cannot be resolved automatically, it appears here with the reason and a suggested action. The system never hides an uncovered slot. For example, a gap reports how many trained people exist, how many are working elsewhere, how many are on leave, and offers options: train a backup, lower the minimum, or change the calendar."

**4:25 to 4:50. Technical approach and testing**
Briefly show `rostersys/engine.py` and the test run in the terminal: `python3 -m unittest discover -s tests -v`.
"The engine plans weekly offs to enforce the six-day rule, allocates each day with the most constrained demand first through five fallback tiers, and then runs an independent validator. There are 21 unit tests and a randomized stress test over 150 scenarios with zero structural failures."

**4:50 to 5:00. Close**
"The code, README, approach note and deployment steps are in the repository. The main next steps are a constraint solver for global optimisation and an admin screen for editing brands and assignments. Thank you."

---

### Recording tips
- Practise once, then record in one take if you can. Pauses are fine.
- If a page is slow on the free host, refresh it before recording.
- Do not read the script word for word; use it as a guide.
- Keep the total under five minutes.
