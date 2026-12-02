"""
5paisa FII/DII Cash Segment Daily Scraper

Source: https://www.5paisa.com/share-market-today/fii-dii-data

IMPORTANT SOURCE LIMITATION:
The 5paisa page is understood to show the current month's data only.
This scraper does not use another provider and cannot reconstruct a date
after 5paisa removes that month from its page. It preserves all dates already
saved in the CSV and updates rows only when 5paisa supplies that date again.
"""

import csv
import logging
import os
import re
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

URL = "https://www.5paisa.com/share-market-today/fii-dii-data"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(BASE_DIR, "fii_dii_cash_history.csv")
LOG_FILE = os.path.join(BASE_DIR, "scraper.log")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

DATE_RE = re.compile(r"^\d{1,2}[\s/-][A-Za-z]{3}[\s/-]\d{4}$", re.IGNORECASE)
CSV_COLUMNS = [
    "Date",
    "FII_Gross_Purchase_Cr",
    "FII_Gross_Sales_Cr",
    "FII_Net_Cr",
    "DII_Gross_Purchase_Cr",
    "DII_Gross_Sales_Cr",
    "DII_Net_Cr",
]
NET_TOLERANCE = 0.15
MAX_GROSS = 200000.0
REQUEST_ATTEMPTS = 3
REQUEST_TIMEOUT = 40

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("fii_dii_scraper")


def fetch_html() -> str:
    """Fetch the 5paisa page with retries and a fresh HTTP session."""
    last_error: Optional[Exception] = None

    for attempt in range(1, REQUEST_ATTEMPTS + 1):
        try:
            with requests.Session() as session:
                response = session.get(
                    URL,
                    headers=HEADERS,
                    timeout=REQUEST_TIMEOUT,
                )
            log.info("5paisa HTTP status: %s (attempt %d/%d)",
                     response.status_code, attempt, REQUEST_ATTEMPTS)
            response.raise_for_status()

            if not response.text.strip():
                raise RuntimeError("5paisa returned an empty HTML response.")

            return response.text

        except (requests.RequestException, RuntimeError) as exc:
            last_error = exc
            log.warning("Fetch attempt %d/%d failed: %s",
                        attempt, REQUEST_ATTEMPTS, exc)
            if attempt < REQUEST_ATTEMPTS:
                time.sleep(5 * attempt)

    raise RuntimeError(f"Could not fetch usable 5paisa HTML: {last_error}")


def clean_number(value: str) -> Optional[float]:
    """Parse values such as '3,623.50' or '-1,864.00'."""
    value = value.strip().replace(",", "").replace("₹", "")
    if value.upper() in {"", "-", "--", "NA", "N/A", "NULL"}:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def validate_row(nums: List[float]) -> Optional[str]:
    fgp, fgs, fnet, dgp, dgs, dnet = nums

    if min(fgp, fgs, dgp, dgs) < 0:
        return "negative gross purchase/sales value"
    if max(fgp, fgs, dgp, dgs) > MAX_GROSS:
        return "gross value exceeds sanity limit"
    if abs((fgp - fgs) - fnet) > NET_TOLERANCE:
        return f"FII net mismatch: expected {fgp - fgs:.2f}, got {fnet:.2f}"
    if abs((dgp - dgs) - dnet) > NET_TOLERANCE:
        return f"DII net mismatch: expected {dgp - dgs:.2f}, got {dnet:.2f}"
    return None


def parse_source_date(value: str):
    """Accept the date formats currently used by 5paisa and its older layout."""
    value = " ".join(value.strip().split())
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%d/%b/%Y",
                "%d %B %Y", "%d-%B-%Y", "%d/%B/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None



def extract_cash_rows(html: str) -> Tuple[List[List[object]], int]:
    """
    Find the table containing the greatest number of date rows.
    Validate every row before marking its date as processed.
    """

    soup = BeautifulSoup(html, "lxml")
    tables = soup.find_all("table")

    if not tables:
        raise RuntimeError(
            "No HTML table found on 5paisa. "
            "The page may be blocked or its layout changed."
        )

    candidates = []

    for table_index, table in enumerate(tables):

        table_rows = []
        date_count = 0

        for tr in table.find_all("tr"):

            cells = [
                cell.get_text(" ", strip=True)
                for cell in tr.find_all(["td", "th"])
            ]

            if not cells or not parse_source_date(cells[0]):
                continue

            date_count += 1
            table_rows.append(cells)

        if date_count:
            candidates.append((date_count, table_index, table_rows))

    if not candidates:

        preview = soup.get_text(" ", strip=True)[:500]

        raise RuntimeError(
            "No recognised date rows found in any 5paisa HTML table. "
            "The page may have changed or data may be loaded dynamically. "
            f"Page text preview: {preview}"
        )

    candidates.sort(key=lambda item: (-item[0], item[1]))

    date_count, table_index, source_rows = candidates[0]

    log.info(
        "Selected 5paisa table index %d with %d date row(s), from %d table(s).",
        table_index,
        date_count,
        len(tables)
    )

    results: List[List[object]] = []
    seen_dates = set()
    rejected = 0

    for cells in source_rows:

        source_date = parse_source_date(cells[0])

        if source_date is None:
            continue

        iso_date = source_date.isoformat()

        # Ignore only dates that have already been successfully processed
        if iso_date in seen_dates:
            continue

        if len(cells) < 7:

            log.warning(
                "Rejected %s: expected at least 7 columns, got %d: %s",
                iso_date,
                len(cells),
                cells
            )

            rejected += 1
            continue

        numbers = [clean_number(value) for value in cells[1:7]]

        if any(value is None for value in numbers):

            log.warning(
                "Rejected %s: unable to parse six numeric fields: %s",
                iso_date,
                cells[1:7]
            )

            rejected += 1
            continue

        numeric_values = [float(value) for value in numbers]

        problem = validate_row(numeric_values)

        if problem:

            log.warning(
                "Rejected %s: %s | values=%s",
                iso_date,
                problem,
                numeric_values
            )

            rejected += 1
            continue

        # Mark date only after successful validation
        seen_dates.add(iso_date)

        results.append([iso_date] + numeric_values)

    return results, rejected

def load_existing() -> Dict[str, List[float]]:
    """Load the existing CSV without discarding historical records."""
    data: Dict[str, List[float]] = {}

    if not os.path.exists(CSV_FILE):
        return data

    with open(CSV_FILE, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        missing_columns = [column for column in CSV_COLUMNS if column not in (reader.fieldnames or [])]
        if missing_columns:
            raise RuntimeError(
                "Existing CSV is missing required columns: " + ", ".join(missing_columns)
            )

        for line_number, row in enumerate(reader, start=2):
            try:
                day = datetime.strptime(row["Date"].strip(), "%Y-%m-%d").date().isoformat()
                values = [float(row[column]) for column in CSV_COLUMNS[1:]]
                data[day] = values
            except (ValueError, TypeError, AttributeError) as exc:
                log.warning("Skipping malformed existing CSV row %d: %s",
                            line_number, exc)

    return data


def save_all(data: Dict[str, List[float]]) -> None:
    """Write the full merged history, oldest date first."""
    temporary_file = CSV_FILE + ".tmp"

    with open(temporary_file, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        for day in sorted(data):
            writer.writerow([day] + data[day])

    os.replace(temporary_file, CSV_FILE)


def merge_rows(rows: List[List[object]]) -> Tuple[int, int]:
    data = load_existing()
    added = []
    updated = []

    for row in rows:
        day = str(row[0])
        values = [float(value) for value in row[1:]]

        if day not in data:
            data[day] = values
            added.append(day)
        elif any(abs(old - new) > 1e-9 for old, new in zip(data[day], values)):
            log.info("Updating existing date %s: old=%s new=%s",
                     day, data[day], values)
            data[day] = values
            updated.append(day)

    if added or updated:
        save_all(data)

    log.info("Merge result: %d added, %d updated, %d total dates.",
             len(added), len(updated), len(data))
    if not added and not updated:
        log.info("CSV is already up to date.")

    return len(added), len(updated)


def main() -> int:
    log.info("Starting 5paisa FII/DII cash-segment scrape.")
    log.info("Source: %s", URL)

    try:
        html = fetch_html()
        rows, rejected = extract_cash_rows(html)

        log.info("Parsed %d valid cash-segment date rows; rejected %d.",
                 len(rows), rejected)

        if rows:
            merge_rows(rows)

        if rejected:
            log.error(
                "%d row(s) were rejected. Review scraper.log; "
                "the source layout or source data may need attention.",
                rejected,
            )
            return 1

        if not rows:
            log.error("No valid rows were parsed from 5paisa.")
            return 1

        log.info("Scraper completed successfully.")
        return 0

    except Exception as exc:
        log.exception("Scraper failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
