"""
Missing trading-day validator for the 5paisa FII/DII CSV.

Checks recent weekdays against fii_dii_cash_history.csv, excluding dates
listed in nse_holidays.txt. Today is checked only from 19:00 IST onward.

This script does not fetch data from another provider. If 5paisa has rolled
over to a new month and no longer displays a missing previous-month date,
the script reports that date; it cannot reconstruct the missing record.
"""

import csv
import os
import sys
from datetime import date, datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(BASE_DIR, "fii_dii_cash_history.csv")
HOLIDAY_FILE = os.path.join(BASE_DIR, "nse_holidays.txt")

LOOKBACK_DAYS = 10
IST = timezone(timedelta(hours=5, minutes=30))
TODAY_CHECK_HOUR = 19


def read_holidays():
    holidays = set()

    if not os.path.exists(HOLIDAY_FILE):
        print("WARNING: nse_holidays.txt not found; no holidays will be excluded.")
        return holidays

    with open(HOLIDAY_FILE, encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                holidays.add(date.fromisoformat(line.split()[0]))
            except ValueError:
                print(f"WARNING: ignoring invalid holiday at line {line_number}: {line}")

    return holidays


def read_csv_dates():
    if not os.path.exists(CSV_FILE):
        raise FileNotFoundError(f"CSV file not found: {CSV_FILE}")

    dates = set()
    with open(CSV_FILE, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        if "Date" not in (reader.fieldnames or []):
            raise ValueError("CSV does not contain the required 'Date' column.")

        for line_number, row in enumerate(reader, start=2):
            raw_date = (row.get("Date") or "").strip()
            if not raw_date:
                print(f"WARNING: blank Date in CSV line {line_number}; skipping.")
                continue
            try:
                dates.add(date.fromisoformat(raw_date))
            except ValueError:
                print(f"WARNING: invalid date in CSV line {line_number}: {raw_date}")

    return dates


def main() -> int:
    try:
        have = read_csv_dates()
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    if not have:
        print("ERROR: CSV contains no valid dates.")
        return 1

    holidays = read_holidays()
    now = datetime.now(IST)
    today = now.date()
    start = max(today - timedelta(days=LOOKBACK_DAYS), min(have))

    missing = []
    day = start

    while day <= today:
        is_weekday = day.weekday() < 5
        is_holiday = day in holidays
        today_not_due = day == today and now.hour < TODAY_CHECK_HOUR

        if is_weekday and not is_holiday and day not in have and not today_not_due:
            missing.append(day)

        day += timedelta(days=1)

    print(f"IST time: {now:%Y-%m-%d %H:%M:%S %Z}")
    print(f"CSV latest date: {max(have).isoformat()}")
    print(f"Validation window: {start.isoformat()} through {today.isoformat()}")

    if missing:
        print(
            "MISSING expected weekday data: "
            + ", ".join(day.isoformat() for day in missing)
        )
        print(
            "These dates are weekdays absent from the CSV and are not listed "
            "in nse_holidays.txt."
        )
        print(
            "5paisa current-month limitation: if the page has rolled over, "
            "this validator cannot recover the prior-month row. Check whether "
            "the date was captured in an earlier run or whether 5paisa still "
            "makes it available."
        )
        return 1

    print(f"OK: no missing weekdays in the last {LOOKBACK_DAYS} calendar days.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
