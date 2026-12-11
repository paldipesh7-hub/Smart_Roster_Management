"""Fictional sample dataset for the Smart Roster Management System.

Everything here is plain data. An operations manager can change brands,
processes, employees and holidays by editing data/config.json (same shape as
this dictionary) without touching the scheduling code.

Conventions
-----------
* Weekdays are integers: 0 = Monday ... 6 = Sunday.
* Calendars:
    "365"         open every day, including Sundays and public holidays
    "DAILY_NO_HOL" open every day except public holidays
    "SUN_HOL_OFF" closed on Sundays and public holidays
* A process may override its brand's calendar with its own "calendar" key.
* "weekday_min" raises the minimum staffing for specific weekdays.
* Employee skills are "BRAND:PROCESS" strings (dedicated assignments).
* Employee "pool" is a list of process codes the employee is trained in for
  EVERY brand of their pod (this is how one person serves several brands).
* "can_backup" marks people who may be pulled in to cover a gap in their pod
  when no qualified person is free.
"""

PODS = [
    {"id": "P1", "name": "Pod Alpha", "lead": "E01"},
    {"id": "P2", "name": "Pod Beta", "lead": "E15"},
    {"id": "P3", "name": "Pod Gamma", "lead": "E16"},
]

BRANDS = [
    # ---- Single-resource brands (8 of 10 = 80%) ----
    {"id": "LUM", "name": "Lumora Skincare", "pod": "P1", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "CS", "min_staff": 1, "weekday_min": {"5": 2}},
                   {"code": "NDR", "min_staff": 1}]},
    {"id": "BNB", "name": "Brew & Bean Coffee", "pod": "P1", "calendar": "365",
     "processes": [{"code": "CS", "min_staff": 1}]},
    {"id": "SNP", "name": "Snackfield Pantry", "pod": "P1", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "ACC", "min_staff": 1}]},
    {"id": "UTH", "name": "Urban Threads", "pod": "P2", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "CS", "min_staff": 1}, {"code": "RET", "min_staff": 1}]},
    {"id": "HMK", "name": "HomeKraft Decor", "pod": "P2", "calendar": "DAILY_NO_HOL",
     "processes": [{"code": "CS", "min_staff": 1}]},
    {"id": "NRG", "name": "Nourish Ghee", "pod": "P2", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "NDR", "min_staff": 1}]},
    {"id": "ZST", "name": "Zest Kitchen Essentials", "pod": "P3", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "CS", "min_staff": 1}, {"code": "NDR", "min_staff": 1}]},
    {"id": "BLM", "name": "Bloom Candles", "pod": "P3", "calendar": "DAILY_NO_HOL",
     "processes": [{"code": "RET", "min_staff": 1}]},
    # ---- Multi-employee brands (2 of 10) ----
    {"id": "FNS", "name": "FitNest Supplements", "pod": "P2", "calendar": "DAILY_NO_HOL",
     "processes": [{"code": "CS", "min_staff": 1}, {"code": "ACC", "min_staff": 1}]},
    {"id": "OKL", "name": "Oakline Furniture", "pod": "P3", "calendar": "SUN_HOL_OFF",
     "processes": [{"code": "CS", "min_staff": 1, "calendar": "365"},
                   {"code": "ACC", "min_staff": 1},
                   {"code": "NDR", "min_staff": 1, "calendar": "DAILY_NO_HOL"}]},
]

# Public holidays (illustrative). Keys are ISO dates.
HOLIDAYS = {
    "2026-12-25": "Christmas Day",
    "2027-01-26": "Republic Day",
}

# Employee fields:
#   id, name, pod, skills, pool, can_backup, pref_off (weekday), absences {iso: kind}
#   absences kinds: LEAVE (planned leave), UNAVAIL (sick / unplanned), COMP (comp-off)
_E = []


def _emp(eid, name, pod, skills=(), pool=(), can_backup=False, pref_off=6, absences=None):
    _E.append({
        "id": eid, "name": name, "pod": pod,
        "skills": list(skills), "pool": list(pool),
        "can_backup": can_backup, "pref_off": pref_off,
        "absences": absences or {},
    })


# Pod leads (oversee their pod, act as last-resort backup)
_emp("E01", "Riya Sharma", "P1", can_backup=True, pref_off=6)
_emp("E15", "Kunal Desai", "P2", can_backup=True, pref_off=6)
_emp("E16", "Neha Iyer", "P3", can_backup=True, pref_off=6)

# Dedicated, single-resource brands and small multi-employee brands
_emp("E02", "Aarav Mehta", "P1", skills=["LUM:CS", "LUM:NDR"], pref_off=6)
_emp("E03", "Diya Kulkarni", "P1", skills=["BNB:CS"], pref_off=2)
_emp("E04", "Rohan Joshi", "P1", skills=["SNP:ACC"], pref_off=6)
_emp("E05", "Ishita Patil", "P2", skills=["UTH:CS", "UTH:RET"], pref_off=6,
     absences={"2027-01-12": "LEAVE", "2027-01-13": "LEAVE"})
_emp("E06", "Vikram Nair", "P2", skills=["HMK:CS"], pref_off=6)
_emp("E07", "Sneha Rao", "P2", skills=["NRG:NDR"], pref_off=6)
_emp("E08", "Karan Singh", "P2", skills=["FNS:CS"], pref_off=6)
_emp("E09", "Pooja Gaikwad", "P2", skills=["FNS:ACC"], pref_off=5,
     absences={"2027-01-08": "LEAVE", "2027-01-09": "LEAVE"})
_emp("E10", "Aditya Pawar", "P3", skills=["ZST:CS", "ZST:NDR"], pref_off=6)
_emp("E11", "Meera Shetty", "P3", skills=["BLM:RET"], pref_off=6)
_emp("E12", "Tanvi Bhosale", "P3", skills=["OKL:CS"], pref_off=0)
_emp("E13", "Siddharth Kadam", "P3", skills=["OKL:ACC"], pref_off=1)
_emp("E14", "Anjali Thakur", "P3", skills=["OKL:NDR"], pref_off=6)

# Shared pool staff: qualified for the listed processes across their pod's brands
_emp("E17", "Harsh Vora", "P1", pool=["CS"], can_backup=True, pref_off=6)
_emp("E18", "Nisha Chavan", "P1", pool=["CS", "ACC"], can_backup=True, pref_off=6)
_emp("E19", "Yash Tiwari", "P1", pool=["CS"], can_backup=True, pref_off=3)
_emp("E20", "Komal Jadhav", "P1", pool=["ACC"], can_backup=True, pref_off=6)
_emp("E21", "Dev Malhotra", "P1", pool=["NDR", "ACC"], can_backup=True, pref_off=6,
     absences={"2027-01-14": "LEAVE"})
_emp("E22", "Shreya Bane", "P1", pool=["NDR"], can_backup=True, pref_off=6)
_emp("E23", "Omkar Salvi", "P1", pool=["CS", "NDR"], can_backup=True, pref_off=4)
_emp("E24", "Gauri Naik", "P1", can_backup=True, pref_off=6)
_emp("E25", "Arjun Pillai", "P2", pool=["CS"], can_backup=True, pref_off=6,
     absences={"2027-01-20": "LEAVE"})
_emp("E26", "Mansi Verma", "P2", pool=["RET", "CS"], can_backup=True, pref_off=6)
_emp("E27", "Tejas Ghanekar", "P2", pool=["ACC"], can_backup=True, pref_off=6)
_emp("E28", "Ritika Oza", "P2", pool=["ACC", "NDR"], can_backup=True, pref_off=2)
_emp("E29", "Sahil Bhatt", "P2", pool=["RET"], can_backup=True, pref_off=6)
_emp("E30", "Pranav Sawant", "P2", pool=["CS"], can_backup=True, pref_off=6)
_emp("E31", "Lata Mishra", "P2", can_backup=True, pref_off=6)
_emp("E32", "Ajay Rane", "P3", pool=["CS"], can_backup=True, pref_off=6)
_emp("E33", "Sonal Parab", "P3", pool=["NDR"], can_backup=True, pref_off=6)
_emp("E34", "Ravi Deshmukh", "P3", pool=["RET", "CS"], can_backup=True, pref_off=5)
_emp("E35", "Trupti Gokhale", "P3", pool=["ACC"], can_backup=True, pref_off=6)
_emp("E36", "Nikhil Sable", "P3", can_backup=True, pref_off=6)

EMPLOYEES = _E
