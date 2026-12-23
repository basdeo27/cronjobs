#!/usr/bin/env python3
"""Turn Brentford FC's ticket on-sale dates into an iCalendar feed."""
import hashlib, json, os, re, sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

URL = "https://www.brentfordfc.com/en/ticket-information"
OUT = Path("docs")
USERS = Path("users.json")
LONDON = ZoneInfo("Europe/London")
REMIND_DAYS = int(os.getenv("REMIND_DAYS", "3"))

MATCH = re.compile(r"^\w{3} (\d{1,2}) (\w{3}) '(\d{2})$")
SALE = re.compile(r"^\w{3} (\d{1,2}) (\w{3}), (\d{1,2}):(\d{2})$")
# Match pages: "<who>: Friday 6 November, 3pm"
TIER = re.compile(r"^(.+?):\s*\w+day (\d{1,2}) (\w+),? (\d{1,2})(?:[.:](\d{2}))?\s*([ap]m)", re.I)
TAPS = re.compile(r"([\d,]+)\s*\+\s*TAPs", re.I)
TYPES = {"member": "member", "season": "season ticket", "premium": "premium seat"}


def fetch(url):
    import requests
    from bs4 import BeautifulSoup
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (personal calendar script)"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup


def lines_of(soup):
    return [" ".join(s.split()) for s in soup.stripped_strings]


def sale_time(day, d, month, hour, minute):
    # Sale dates have no year: use the latest one not after the match.
    year = day.year if (month, d) <= (day.month, day.day) else day.year - 1
    return datetime(year, month, d, hour, minute, tzinfo=LONDON)


def parse_tiers(soup, day):
    tiers = []
    # Read whole list items, so bold tags don't split words apart.
    for item in soup.find_all(["li", "p"]):
        text = " ".join(item.get_text().split())
        if m := TIER.match(text):
            hour = int(m[4]) % 12 + (12 if m[6].lower() == "pm" else 0)
            month = datetime.strptime(m[3][:3], "%b").month
            tiers.append((m[1], sale_time(day, int(m[2]), month, hour, int(m[5] or 0))))
    return tiers


def all_sales():
    soup = fetch(URL)
    listing = parse(lines_of(soup))
    fixtures = list(dict.fromkeys(s[:3] for s in listing))
    links = [urljoin(URL, a["href"]) for a in soup.find_all("a", href=True)
             if a.get_text(strip=True).lower() == "find out more"]
    if len(links) != len(fixtures):
        sys.exit("Fixtures and 'Find out more' links don't line up.")
    sales = []
    for fixture, link in zip(fixtures, links):
        tiers = parse_tiers(fetch(link), fixture[2])
        if not tiers:
            print(f"Note: using listing dates for {fixture[0]}")
            tiers = [(s[3], s[4]) for s in listing if s[:3] == fixture]
        sales += [(*fixture, who, when) for who, when in tiers]
    return sales


def eligible(who, user):
    text = who.lower()
    needed = TAPS.search(who)
    if needed and user["taps"] < int(needed[1].replace(",", "")):
        return False
    return TYPES[user["type"]] in text


def first_eligible(sales, user):
    """The earliest window this person qualifies for, one per fixture."""
    best = {}
    for sale in sales:
        fixture = sale[:3]
        if eligible(sale[3], user) and (fixture not in best or sale[4] < best[fixture][4]):
            best[fixture] = sale
    return list(best.values())


def parse(lines):
    match, sales = None, []
    for i, line in enumerate(lines):
        if m := MATCH.match(line):
            day = datetime.strptime(f"{m[1]} {m[2]} 20{m[3]}", "%d %b %Y").date()
            match = (lines[i - 2], lines[i - 1], day)  # opponent, Home/Away, date
        elif match and (s := SALE.match(line)):
            opponent, venue, day = match
            month = datetime.strptime(s[2], "%b").month
            when = sale_time(day, int(s[1]), month, int(s[3]), int(s[4]))
            sales.append((opponent, venue, day, lines[i - 1], when))
    return sales


def esc(text):
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")


def event(key, summary, start, end, description):
    uid = hashlib.sha1(key.encode()).hexdigest()
    if isinstance(start, datetime):
        fmt = lambda d: ":" + d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    else:
        fmt = lambda d: ";VALUE=DATE:" + d.strftime("%Y%m%d")
    return ["BEGIN:VEVENT", f"UID:{uid}@brentford-tickets", "DTSTAMP:20260101T000000Z",
            "DTSTART" + fmt(start), "DTEND" + fmt(end),
            f"SUMMARY:{esc(summary)}", f"DESCRIPTION:{esc(description)}", "END:VEVENT"]


def build(sales):
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//brentford-tickets//EN",
           "X-WR-CALNAME:Brentford ticket sales"]
    for opponent, venue, day, who, when in sales:
        key = f"{opponent}|{venue}|{day}"
        desc = f"{who}. Match: {day:%a %d %b %Y}. {URL}"
        title = f"{opponent} ({venue[0]}) tickets"
        out += event(key, f"On sale: {title} - {who}", when, when + timedelta(minutes=30), desc)
        remind = when.date() - timedelta(days=REMIND_DAYS)
        out += event(key + "|remind", f"Coming up {when:%a %d %b %H:%M}: {title} - {who}",
                     remind, remind + timedelta(days=1), desc)
    return "\r\n".join(out + ["END:VCALENDAR", ""])


if __name__ == "__main__":
    users = json.loads(os.getenv("USERS_JSON") or USERS.read_text(encoding="utf-8"))
    sales = all_sales()
    if not sales:  # fail loudly and keep the last good files
        sys.exit("No sale dates found: the page layout may have changed.")
    OUT.mkdir(exist_ok=True)
    for name, user in users.items():
        mine = first_eligible(sales, user)
        (OUT / f"{name}.ics").write_text(build(mine), encoding="utf-8", newline="")
        print(f"Generated {len(mine)} ticket windows")
        for o, v, d, who, when in mine:
            print(f"  {when:%d %b %H:%M}  {o} ({v})  {who}")
