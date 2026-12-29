"""Build wrapped.html, an interactive Google Calendar Wrapped.

    .venv/bin/python build_wrapped.py

Reads both calendars (read-only), aggregates them, and injects the result into
template.html. 
"""

import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from gcsa.google_calendar import GoogleCalendar

HERE = Path(__file__).parent
YEAR = 2026
PERSONAL_ID = "jasminecxu21@gmail.com"
WORK_ID = ("48400e51f57416ca539205fc228941da013ff245f6d003e80132145b77826125"
           "@group.calendar.google.com")
BLOCKS_ID = ("63e9f0a710d0ec8179b2ad4b39ec4b8c025b747258ad97fbe1a01e3b943536b6"
             "@group.calendar.google.com")

# color ID to label mapping
LABEL_MAP = {"1": "Gym", "3": "Family/Friends", "4": "Events"}

# fixed order: also the color order in template.html
CATEGORIES = ["Family/Friends", "Work", "Classes", "Study/Recruiting/Developing",
              "Gym", "Events", "Everything else"]

# events to skip - some events I retained on the calendar even if I did not attend
SKIP = re.compile(r"\bSKIP(PED)?\b|^CANCELLED|^Run TF-IDF$", re.I)

# unlabeled ("Default") events that are really coursework / job search 
STUDY = re.compile(
    r"revision|dino (project|readings|discussion)|dinos? |encyclopedia|\bHW\d?\b|\bBAX\b|\bLIN\b|\bSDS\b(?! party)"
    r"|\bCS project|\bGEO\b|MLDS|interview|job apps|networking|assessment|"
    r"managerial tasks|^PCL booking|to study at|office hours|officer meeting|"
    r"lab meeting|semantics workshop|datahack|general meeting|corporate relations|"
    r"technical prep|IBM prep|collaborative.filtering|sotd_decider|swiftmind|"
    r"scheduling|emails|assignments", re.I)

# names for regex extraction; case sensitive to prevent matching inside other words
PEOPLE = {
    n: rf"\b{n}\b" for n in [
        "Connor", "Hannah", "Elsa", "Kenadi", "Lauren", "Batyr", "tallJason",
        "Barnett", "Michelle", "Vivian", "Anjie", "Alex", "Gigi", "Laura",
        "Tan", "Kat", "Brady", "Anagaby", "Shreyas", "Authencia", "Yaksh",
        "Christian", "Rohan", "Zohaib", "Jenny", "Justin", "Chauncey", "Jas",
        "Julia", "Walt", "Owen", "Ian", "Kade", "Chris", "Enrique", "Tommy",
        "Kylie", "Gayson", "Zuhayr", "Khang", "Olivia", "Catherine", "Cole",
        "Jiant", "Rachel", "Inhae", "Raunak", "Nathan", "Lakshmi", "Nick"]
}

PEOPLE.update({
    "Sydney": r"\bSydney\b|\bSyndey\b",
    "Enrique": r"\bENRIQUE\b|\bEnrique\b",
    "Mom": r"\bMom\b|\bmom\b",
    "外婆 & 外公": r"外婆|外公|\bWaipo\b",
    "爷爷 & 奶奶": r"爷爷|奶奶",
    "The girls / roomies": r"\bthe girls\b|\bRoomies?\b",
    # negative lookbehind/ahead to prevent counting these incidences of family as my family
    "Family": r"(?<!Connor's )\bfamily\b|\bFamily (?!Guy)",
})
GROUPS = {"The girls / roomies", "Family"}

# Names in the title, but not time spent with that person
NOT_WITH = {
    "Kenadi": r"grad gifts", "Lauren": r"grad gifts",
    "Nick": r"Allie & Nick",       # the wedding couple, not friend Nick
    "Olivia": r"Olivia Rodrigo",
    "Jas": r"Jasmine",
    "Family": r"w/ Connor and family",
}
# Classes and interviews name professors / interviewers, not company
NOT_SOCIAL = re.compile(r"^\[|interview|office hours|Meeting with", re.I)

# "Home!" is the Austin apartment, "Home" is Katy. From MOVED on, "Home!" is Argosy.
MOVED = date(YEAR, 8, 3)

# (regex on raw location, display name, kind). First match wins.
PLACES = [
    (r"^home!$", "Home! (Austin)", "Homes"),
    (r"^home$", "Home (Katy)", "Homes"),
    (r"^argosy", "Argosy", "Homes"),
    (r"^connor's", "Connor's place", "Homes"),
    (r"cabel[\"']s|cain & abel", "Cain & Abel's", "Food & drink"),
    (r"^RRH", "Rowling Hall (RRH)", "Campus"),
    (r"^WCP", "WCP", "Campus"),
    (r"^PCL|perry", "PCL library", "Campus"),
    (r"^UTC\b", "University Teaching Center (UTC)", "Campus"),
    (r"^WAG\b", "Waggener Hall (WAG)", "Campus"),
    (r"^GSB\b", "Graduate School of Business (GSB)", "Campus"),
    (r"^JGB\b", "Jackson Geosciences (JGB)", "Campus"),
    (r"^RLP\b", "Patton Hall (RLP)", "Campus"),
    (r"^GDC\b", "Gates Dell Complex (GDC)", "Campus"),
    (r"^WEL\b|^welch", "Welch Hall (WEL)", "Campus"),
    (r"^(CBA|EER|ECJ)\b", None, "Campus"),
    (r"life science library|etter-harbin|clark field|whitaker", None, "Campus"),
    (r"texas union", "Texas Union", "Campus"),
    (r"^gregory gym|outside greg", "Gregory Gym", "Gyms"),
    (r"^gold's gym", "Gold's Gym Burnet", "Gyms"),
    (r"the standard at austin", "The Standard (apartment gym)", "Gyms"),
    (r"^cross creek ranch fitness", "Cross Creek Ranch", "Gyms"),
    (r"^crunch fitness - katy", "Crunch Katy", "Gyms"),
    (r"^ut recreational", "UT Rec Center", "Gyms"),
    (r"crunch fitness|bouldering|recreation center", None, "Gyms"),
    (r"^(h-?e-?b)\b", "H-E-B", "Shops"),
    (r"^costco", "Costco", "Shops"),
    (r"^trader joe", "Trader Joe's", "Shops"),
    (r"barton creek (mall|square)|amc barton creek|^2901 capital", "Barton Creek Square", "Shops"),
    (r"^(the )?domain\b(?! 12)", "The Domain", "Shops"),
    (r"99 ranch|bookpeople|home depot|walmart|target|best buy|ikea|kendra|"
     r"world market|whole foods|lowe's|daiso|records|katy mills", None, "Shops"),
    (r"cabo bob", "Cabo Bob's", "Food & drink"),
    (r"summer moon", "Summer Moon Coffee", "Food & drink"),
    (r"palomino", "Palomino Coffee", "Food & drink"),
    (r"victory lap", "Victory Lap", "Food & drink"),
    (r"外婆|外公", "外婆 & 外公's", "Homes"),
    (r"^zilker", "Zilker Park", "Out & about"),
    (r"chicha|shipley|latchkey|atown|roastery|^centro|^loro|taste of texas|"
     r"blenders|vinaigrette|snow ball|juiceland|tavern|casa chapala|maki toki|"
     r"me'khun", None, "Food & drink"),
    (r"coffee|sushi|sakana|pizz|seafood|cantina|cafe|kitchen|raku|chipotle|"
     r"noodle|restaurant|ramen|tea|cava|sweetgreen|bbq|hot pot|opa|soupgreen|"
     r"hokkaisen|taco|cheesecake|amy's|tumble|^fig$|^nido|barb's|chuy", None, "Food & drink"),
    (r"kenadi's|lauren's|sydney's|sydney and elsa|ian's", None, "Homes"),
]

# irrelevant locations
PLACE_DROP = re.compile(r"teams meeting|^\+?\d[\d\- ]+$|clinic|^littl$", re.I)

GYM_TYPES = [
    (r"back", "Back and biceps"), (r"leg|glute", "Legs and glutes"),
    (r"shoulder|push|chest", "Push and abs"),
    (r"", "Cardio / other"),
]

def fetch():
    """Timed events from both calendars, as naive local datetimes."""
    
    api = GoogleCalendar(PERSONAL_ID, credentials_path=str(HERE / "credentials.json"),
                         token_path=str(HERE / "token.pickle"))
    timed, all_day = [], []
    for cal, cal_id in (("personal", PERSONAL_ID), ("work", WORK_ID), ("blocks", BLOCKS_ID)):
        # single_events expands recurring events; without it a class that met
        # 40 times is returned (and counted) once. time_max is exclusive.
        for e in api.get_events(calendar_id=cal_id, time_min=datetime(YEAR, 1, 1),
                                time_max=datetime(YEAR + 1, 1, 1), single_events=True):
            if not e.summary or SKIP.search(e.summary):
                continue
            if cal == "personal" and e.organizer.email != PERSONAL_ID:
                continue
            ev = {"cal": cal, "name": e.summary.strip(), "color": e.color_id,
                  "loc": (e.location or "").strip(), "start": e.start, "end": e.end}
            if isinstance(e.start, datetime):
                # The China trip was logged from a calendar set to Austin time
                shift = (timedelta(hours=13)
                         if date(YEAR, 5, 15) < e.start.date() < date(YEAR, 6, 2)
                         else timedelta())
                ev["start"] = e.start.replace(tzinfo=None) + shift
                ev["end"] = ev["start"] + (e.end - e.start)
                timed.append(ev)
            else:
                all_day.append(ev)
    return timed, all_day


def is_gym(ev):
    return ev["cal"] == "personal" and re.search(r"\bgym\b", ev["name"], re.I)


def categorize(ev):
    if ev["cal"] == "work":
        return "Work"
    if ev["cal"] == "blocks": 
        return "Study/Recruiting/Developing"
    # events like "Gym ... w/ Connor" should not be labeled Family/Friends
    if is_gym(ev):
        return "Gym"
    # I formatted all classes in a consistent way
    if ev["name"].startswith("["):
        return "Classes"
    if ev["color"] in LABEL_MAP:
        return LABEL_MAP[ev["color"]]
    return "Study/Recruiting/Developing" if STUDY.search(ev["name"]) else "Everything else"


def minutes(ev):
    return (ev["end"] - ev["start"]).total_seconds() / 60


def day_index(d):
    return (d - date(YEAR, 1, 1)).days


def set_net_times(events):
    """Set ev["net"]: the event's own time, as non-overlapping [start, end] intervals.

    Overlapping events both count, but the shorter one's time is subtracted from
    the longer one: a 1 h gym session in a 5 h hangout leaves 1 h gym + 4 h hangout.
    Events of equal length split the overlap evenly.
    """
    origin = datetime(YEAR, 1, 1)
    slots = [None] * ((date(YEAR + 1, 1, 1) - date(YEAR, 1, 1)).days * 1440)
    for ev in events:
        ev["net"] = []
    # Longest first, so each shorter event takes its minutes out of the longer ones
    ordered = sorted(events, key=minutes, reverse=True)
    for i, ev in enumerate(ordered):
        a = int((ev["start"] - origin).total_seconds() // 60)
        span = range(max(a, 0), min(a + int(minutes(ev)), len(slots)))
        ties = [m for m in span if slots[m] is not None
                and minutes(ordered[slots[m]]) == minutes(ev)]
        keep = set(ties[:len(ties) // 2])
        for m in span:
            if m not in keep:
                slots[m] = i
    start = 0
    for m in range(1, len(slots) + 1):
        if m == len(slots) or slots[m] != slots[start]:
            if slots[start] is not None:
                ordered[slots[start]]["net"].append(
                    [origin + timedelta(minutes=start), origin + timedelta(minutes=m)])
            start = m


def day_segments(events):
    """[day, start minute, end minute, category] pieces for the year chart."""
    segments = []
    for ev in events:
        for s, e in ev["net"]:
            while s < e:
                midnight = datetime.combine(s.date() + timedelta(days=1), datetime.min.time())
                stop = min(e, midnight)
                a = s.hour * 60 + s.minute
                segments.append([day_index(s.date()), a,
                                 a + int((stop - s).total_seconds() // 60),
                                 CATEGORIES.index(ev["cat"])])
                s = stop
    # Join back-to-back pieces of the same category
    out = []
    for seg in sorted(segments):
        if out and out[-1][0] == seg[0] and out[-1][2] == seg[1] and out[-1][3] == seg[3]:
            out[-1][2] = seg[2]
        else:
            out.append(seg)
    return out


def merged(events):
    """Non-overlapping [start, end] intervals covering the events."""
    out = []
    for s, e in sorted((ev["start"], ev["end"]) for ev in events):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def hours(intervals):
    return sum((e - s).total_seconds() for s, e in intervals) / 3600


def monthly(intervals):
    out = [0.0] * 12
    for s, e in intervals:
        out[s.month - 1] += (e - s).total_seconds() / 3600
    return [round(x, 1) for x in out]


def classify_place(raw, day):
    raw = raw.strip().replace("’", "'")
    if not raw or PLACE_DROP.search(raw):
        return None
    if raw.lower() == "home!" and day >= MOVED:
        raw = "Argosy"
    for pattern, name, kind in PLACES:
        m = re.search(pattern, raw, re.I)
        if m:
            if name is None:
                name = (m.group(0).upper() if kind == "Campus"
                        else raw.split(",")[0].strip())
            return name, kind
    return raw.split(",")[0].strip(), "Out & about"


def stops(ev):
    """'Cabel's -> Home!' is two stops."""
    found = [classify_place(p, ev["start"].date())
             for p in re.split(r"\s*->\s*|\s+/\s+", ev["loc"])]
    return list(dict.fromkeys(f for f in found if f))


def build_gym(timed):
    sessions = []
    for ev in sorted(filter(is_gym, timed), key=lambda e: e["start"]):
        d = day_index(ev["start"].date())
        if "(cont" in ev["name"] and sessions and sessions[-1]["d"] == d:
            sessions[-1]["min"] += round(hours(ev["net"]) * 60)   # same session, resumed
            continue
        kind = next(t for p, t in GYM_TYPES if re.search(p, ev["name"], re.I))
        place = stops(ev)
        sessions.append({"d": d, "at": ev["start"].hour * 60 + ev["start"].minute,
                         "min": round(hours(ev["net"]) * 60), "type": kind,
                         "where": place[0][0] if place else None,
                         "connor": bool(re.search(r"\bConnor\b", ev["name"]))})
    return sessions


def build_places(timed):
    timed = [ev for ev in timed if ev["cal"] == "personal"]   # no work locations
    visits, hrs = defaultdict(lambda: [0] * 12), defaultdict(lambda: [0.0] * 12)
    kinds, located = {}, 0
    for ev in timed:
        found = stops(ev)
        located += bool(found)
        for name, kind in found:
            kinds[name] = kind
            m = ev["start"].month - 1
            visits[name][m] += 1
            # A multi-stop event does not say how long each stop took
            hrs[name][m] += hours(ev["net"]) / len(found)
    rows = [{"name": n, "kind": kinds[n], "visits": visits[n],
             "hours": [round(h, 2) for h in hrs[n]]} for n in kinds]
    rows.sort(key=lambda r: -sum(r["visits"]))
    return {"distinct": len(rows), "once": sum(sum(r["visits"]) == 1 for r in rows),
            "located": located, "events": len(timed),
            "eats": sum(r["kind"] == "Food & drink" for r in rows),
            "rows": [r for r in rows if sum(r["visits"]) > 1]}


def build_people(timed, all_day):
    tagged = defaultdict(list)
    for ev in timed + all_day:
        if ev["cal"] != "personal" or NOT_SOCIAL.search(ev["name"]):
            continue
        text = ev["name"].replace("’", "'")
        for name, pattern in PEOPLE.items():
            if re.search(pattern, text) and not (
                    name in NOT_WITH and re.search(NOT_WITH[name], text)):
                tagged[name].append(ev)
    rows = []
    for name, evs in tagged.items():
        t = [e for e in evs if isinstance(e["start"], datetime)]
        spans = sorted(i for e in t for i in e["net"])
        together = Counter(o for o in tagged if o != name and o not in GROUPS
                           for e in evs if any(e is x for x in tagged[o]))
        spots = Counter(p for e in t for p, _ in stops(e))
        longest = max(merged(t), key=lambda s: s[1] - s[0], default=None)
        rows.append({
            "name": name, "group": name in GROUPS, "hours": round(hours(spans), 1),
            "events": len(evs), "allDay": len(evs) - len(t), "months": monthly(spans),
            "longest": longest and {"h": round(hours([longest]), 1),
                                    "d": day_index(longest[0].date())},
            "spots": [p for p, _ in spots.most_common(3)],
            "with": [[p, c] for p, c in together.most_common(4)],
            # Midnight-8am share, i.e. mostly sleepovers
            "overnight": round(sum(
                max(0, (min(e, datetime.combine(d, datetime.min.time()) + timedelta(hours=8))
                        - max(s, datetime.combine(d, datetime.min.time()))).total_seconds())
                for s, e in spans
                for d in {s.date(), e.date()}) / 3600, 1)})
    rows.sort(key=lambda r: (-r["hours"], -r["events"]))
    return rows


def report_unknown_names(timed, all_day):
    """Capitalized words after 'w/' that no rule recognizes."""
    unknown = Counter()
    for ev in timed + all_day:
        if ev["cal"] != "personal" or NOT_SOCIAL.search(ev["name"]):
            continue
        m = re.search(r"\bw/?\s+(.*)", ev["name"])
        for word in re.findall(r"\b[A-Z][a-z]+\b", m.group(1)) if m else []:
            if not any(re.search(p, word) for p in PEOPLE.values()):
                unknown[word] += 1
    if unknown:
        print("Not counted as people (add to PEOPLE if they are):", dict(unknown))


def main():
    timed, all_day = fetch()
    for ev in timed:
        ev["cat"] = categorize(ev)
    set_net_times(timed)
    data = {
        "year": YEAR, "built": date.today().isoformat(), "cats": CATEGORIES,
        "segments": day_segments(timed),
        "gym": build_gym(timed),
        "places": build_places(timed),
        "people": build_people(timed, all_day),
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (HERE / "template.html").read_text().replace("__DATA__", payload)
    (HERE / "wrapped.html").write_text(html)
    (HERE / "index.html").write_text(html)   # same page, for GitHub Pages

    totals = Counter()
    for _, a, b, c in data["segments"]:
        totals[CATEGORIES[c]] += (b - a) / 60
    print({k: round(v, 1) for k, v in totals.most_common()}, round(sum(totals.values()), 1))
    report_unknown_names(timed, all_day)
    print(f"Wrote wrapped.html and index.html ({len(html) / 1024:.0f} KB)")
    return data, timed, all_day


if __name__ == "__main__":
    main()
