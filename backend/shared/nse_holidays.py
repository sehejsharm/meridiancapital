"""NSE's published trading holidays, loaded into the calendar automatically.

These are the closures of the equity and equity-derivatives (F&O) segments as
NSE announced them, including closures it declared after the year's list came
out (15 Jan 2026, for the Maharashtra municipal elections). 2027 is NSE circular
NSE/FAOP/78112 of 22 December 2026 (BSE's notice 20261222-8 has the same ten).
Only weekday closures are listed: a weekend is never a session anyway. Sessions NSE holds
outside its calendar, such as Muhurat trading on a Sunday, are in
SPECIAL_SESSIONS below: on those days the operator decides what trades.

The list ships with the code, so a fresh install knows the year's closures
without anyone typing them in. Each date is loaded once (see
``Database.seed_holidays``): a date the operator removes stays removed, and a
year added here later is picked up on the next restart.

NSE publishes the next year's list in December. Add it here when it does: from
26 December the desk says on the phone and on Controls that it is missing
(``shared.market_calendar.year_without_list``).
"""

from __future__ import annotations

SOURCE = "NSE"

# Sessions outside the normal calendar. Muhurat trading 2026: Sunday 8 November,
# trading from 14:20 IST (NSE circular). Published closing times differ (15:30
# and 15:40); the earlier one is used, so an algorithm is never left running past
# the close. Edit it on the Controls page once NSE's circular confirms the time.
SPECIAL_SESSIONS = {
    "2026-11-08": {"open": "14:20", "close": "15:30", "label": "Muhurat trading (Diwali)"},
}

NSE_HOLIDAYS: dict[str, str] = {
    "2026-01-15": "Municipal Corporation Election — Maharashtra",
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day",
    "2027-03-10": "Id-Ul-Fitr",
    "2027-03-22": "Holi",
    "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2027-04-15": "Shri Ram Navami",
    "2027-04-19": "Shri Mahavir Jayanti",
    "2027-05-17": "Bakri Id",
    "2027-06-16": "Muharram",
    "2027-10-29": "Diwali Laxmi Pujan",
}

# The years the list above is complete for.
YEARS_COVERED = frozenset(int(d[:4]) for d in NSE_HOLIDAYS)
