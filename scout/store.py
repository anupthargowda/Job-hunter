"""Save jobs to Google Sheets (or a local CSV when no Google credentials are set)."""
from __future__ import annotations

import csv
import json
import os
from datetime import date
from pathlib import Path

from .models import Job

COLUMNS = [
    "Job ID", "Status", "Score", "Job title", "Company", "Eligibility", "Eligibility reason",
    "Location", "Date posted", "Date found", "Source", "Job link", "Apply link",
    "Company website", "Company size", "Salary", "Fit reason", "Gaps", "Key requirements",
    # Filled later by Agent 2 and by you:
    "Recruiter / hiring manager", "Recruiter LinkedIn search", "Contact email", "Draft note", "My notes",
    # Added for Agent 2 (kept at the end so older rows stay lined up):
    "Follow-up message", "Outreach date", "Job description (for agents)",
    "Priority",
    # Filled by the contacts job (python -m scout.contacts):
    "Hiring manager", "CEO / founder", "Recruiter", "Contacts checked",
]


def priority_label(posted: str | date | None, today: date | None = None) -> str:
    """Priority 1 = posted in the last 7 days, Priority 2 = 8 to 21 days ago, Older = before that."""
    today = today or date.today()
    if isinstance(posted, str):
        try:
            posted = date.fromisoformat(posted[:10])
        except ValueError:
            posted = None
    if posted is None:
        return "Priority 2"
    age = (today - posted).days
    if age <= 7:
        return "Priority 1"
    if age <= 21:
        return "Priority 2"
    return "Older"


PRIORITY_COLOURS = {"Priority 1": {"red": 0.85, "green": 0.94, "blue": 0.83},   # light green
                    "Priority 2": {"red": 1.0, "green": 0.95, "blue": 0.8},     # light yellow
                    "Older": {"red": 1.0, "green": 1.0, "blue": 1.0}}

STATUSES = ["New", "Shortlisted", "Check eligibility", "Interested", "Outreach ready", "Contacted",
            "Applied", "Interview", "Offer", "Rejected", "Not interested", "Not remote", "Closed"]


def to_row(job: Job) -> list[str]:
    return [
        job.job_id, job.status, str(job.score), job.title, job.company, job.eligibility,
        job.eligibility_reason, job.location,
        job.posted.date().isoformat() if job.posted else "", date.today().isoformat(),
        job.source, job.url, job.apply_url, job.company_website, job.company_size, job.salary,
        job.fit_reason, job.gaps, " | ".join(job.key_requirements),
        "", "", "", "", "",
        "", "", job.description[:4000],
        priority_label(job.posted.date() if job.posted else None),
    ]


class SheetStore:
    """Jobs tab in a Google Sheet shared with a service account."""

    def __init__(self, sheet_id: str, creds_json: str, tab: str = "Jobs"):
        import gspread  # imported here so local tests don't need it
        from google.oauth2.service_account import Credentials

        creds = Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"])
        book = gspread.authorize(creds).open_by_key(sheet_id)
        self.book = book
        try:
            self.ws = book.worksheet(tab)
        except gspread.WorksheetNotFound:
            self.ws = book.add_worksheet(title=tab, rows=2000, cols=len(COLUMNS))
        if self.ws.col_count < len(COLUMNS):
            self.ws.add_cols(len(COLUMNS) - self.ws.col_count)
        if self.ws.row_values(1) != COLUMNS:
            self.ws.update(range_name="A1", values=[COLUMNS])
            self.ws.freeze(rows=1)
        self._status_dropdown(book)   # keeps the Status choices up to date

    def _status_dropdown(self, book) -> None:
        """Make the Status column a one-click dropdown."""
        book.batch_update({"requests": [{"setDataValidation": {
            "range": {"sheetId": self.ws.id, "startRowIndex": 1, "endRowIndex": 5000,
                      "startColumnIndex": 1, "endColumnIndex": 2},
            "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": s} for s in STATUSES]},
                     "showCustomUi": True, "strict": False}}}]})

    def rows(self) -> list[dict]:
        """Every job row as a dict, with its sheet row number under '_row'."""
        values = self.ws.get_all_values()
        out = []
        for i, row in enumerate(values[1:], start=2):
            row = row + [""] * (len(COLUMNS) - len(row))
            d = dict(zip(COLUMNS, row))
            d["_row"] = i
            out.append(d)
        return out

    def update_row(self, row_number: int, changes: dict) -> None:
        from gspread.utils import rowcol_to_a1
        data = [{"range": rowcol_to_a1(row_number, COLUMNS.index(col) + 1), "values": [[val]]}
                for col, val in changes.items()]
        self.ws.batch_update(data, value_input_option="USER_ENTERED")

    def seen_ids(self) -> set[str]:
        return set(self.ws.col_values(1)[1:])

    def refresh_priority(self) -> dict:
        """Re-label every row by age and colour it: green = Priority 1, yellow = Priority 2.
        Rows marked Not eligible keep their red."""
        from gspread.utils import rowcol_to_a1
        col = COLUMNS.index("Priority") + 1
        values, formats, counts = [], [], {}
        for r in self.rows():
            if r.get("Eligibility") == "Not eligible":
                continue
            label = priority_label(r.get("Date posted") or None)
            counts[label] = counts.get(label, 0) + 1
            if r.get("Priority") != label:
                values.append({"range": rowcol_to_a1(r["_row"], col), "values": [[label]]})
            formats.append({"range": f"A{r['_row']}:AF{r['_row']}",
                            "format": {"backgroundColor": PRIORITY_COLOURS[label]}})
        if values:
            self.ws.batch_update(values, value_input_option="USER_ENTERED")
        for i in range(0, len(formats), 200):
            self.ws.batch_format(formats[i:i + 200])
        return counts

    def clear(self) -> None:
        """Remove every job row, keep the header."""
        self.ws.batch_clear(["A2:AF"])

    def append(self, jobs: list[Job]) -> None:
        """Insert new jobs at the top (under the header), newest first, so the latest is always on top."""
        if jobs:
            self.ws.insert_rows([to_row(j) for j in jobs], row=2, value_input_option="USER_ENTERED")


class CsvStore:
    """Fallback for local runs: data/jobs.csv."""

    def __init__(self, path: str = "data/jobs.csv"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("w", newline="") as f:
                csv.writer(f).writerow(COLUMNS)

    def seen_ids(self) -> set[str]:
        with self.path.open(newline="") as f:
            return {row["Job ID"] for row in csv.DictReader(f)}

    def clear(self) -> None:
        with self.path.open("w", newline="") as f:
            csv.writer(f).writerow(COLUMNS)

    def append(self, jobs: list[Job]) -> None:
        with self.path.open("a", newline="") as f:
            csv.writer(f).writerows(to_row(j) for j in jobs)

    def rows(self) -> list[dict]:
        with self.path.open(newline="") as f:
            out = []
            for i, row in enumerate(csv.DictReader(f), start=2):
                row = {c: row.get(c) or "" for c in COLUMNS}
                row["_row"] = i
                out.append(row)
            return out

    def update_row(self, row_number: int, changes: dict) -> None:
        with self.path.open(newline="") as f:
            data = list(csv.reader(f))
        target = data[row_number - 1]
        target += [""] * (len(COLUMNS) - len(target))
        for col, val in changes.items():
            target[COLUMNS.index(col)] = val
        with self.path.open("w", newline="") as f:
            csv.writer(f).writerows(data)


def open_store():
    sheet_id = os.environ.get("SHEET_ID", "").strip()
    creds = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if sheet_id and creds:
        return SheetStore(sheet_id, creds)
    return CsvStore()


# --- Outreach tab: one row per person to contact ------------------------------

OUTREACH_COLUMNS = [
    "ID", "Status", "Company", "Job title", "Person", "Role", "Person title", "LinkedIn", "Email",
    "LinkedIn note", "Email subject", "Email body", "Follow-up message", "Version", "My feedback",
    "Telegram message", "Created", "Updated", "Sent", "Job ID", "Job link",
]
OUTREACH_STATUSES = ["Awaiting approval", "Changes requested", "Approved - send on LinkedIn",
                     "Email sent", "Sent on LinkedIn", "Replied", "Skipped"]


class SheetTab:
    """Any tab in the same Google Sheet, with its own columns."""

    def __init__(self, book, name: str, columns: list[str]):
        import gspread
        self.columns = columns
        try:
            self.ws = book.worksheet(name)
        except gspread.WorksheetNotFound:
            self.ws = book.add_worksheet(title=name, rows=2000, cols=len(columns))
        if self.ws.row_values(1) != columns:
            self.ws.update(range_name="A1", values=[columns])
            self.ws.freeze(rows=1)

    def rows(self) -> list[dict]:
        values = self.ws.get_all_values()
        out = []
        for i, row in enumerate(values[1:], start=2):
            row = row + [""] * (len(self.columns) - len(row))
            d = dict(zip(self.columns, row))
            d["_row"] = i
            out.append(d)
        return out

    def append(self, rows: list[dict]) -> None:
        if rows:
            self.ws.append_rows([[r.get(c, "") for c in self.columns] for r in rows],
                                value_input_option="RAW")

    def update_row(self, row_number: int, changes: dict) -> None:
        from gspread.utils import rowcol_to_a1
        self.ws.batch_update([{"range": rowcol_to_a1(row_number, self.columns.index(c) + 1), "values": [[v]]}
                              for c, v in changes.items()], value_input_option="RAW")


class CsvTab:
    def __init__(self, path: str, columns: list[str]):
        self.path, self.columns = Path(path), columns
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("w", newline="") as f:
                csv.writer(f).writerow(columns)

    def rows(self) -> list[dict]:
        with self.path.open(newline="") as f:
            out = []
            for i, row in enumerate(csv.DictReader(f), start=2):
                row = {c: row.get(c) or "" for c in self.columns}
                row["_row"] = i
                out.append(row)
            return out

    def append(self, rows: list[dict]) -> None:
        with self.path.open("a", newline="") as f:
            csv.writer(f).writerows([[r.get(c, "") for c in self.columns] for r in rows])

    def update_row(self, row_number: int, changes: dict) -> None:
        with self.path.open(newline="") as f:
            data = list(csv.reader(f))
        target = data[row_number - 1]
        target += [""] * (len(self.columns) - len(target))
        for c, v in changes.items():
            target[self.columns.index(c)] = v
        with self.path.open("w", newline="") as f:
            csv.writer(f).writerows(data)


def open_outreach_tab(jobs_store):
    """The Outreach tab next to the Jobs tab (or data/outreach.csv locally)."""
    if isinstance(jobs_store, SheetStore):
        return SheetTab(jobs_store.book, "Outreach", OUTREACH_COLUMNS)
    return CsvTab(str(Path(jobs_store.path).with_name("outreach.csv")), OUTREACH_COLUMNS)
