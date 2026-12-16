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
]


def to_row(job: Job) -> list[str]:
    return [
        job.job_id, job.status, str(job.score), job.title, job.company, job.eligibility,
        job.eligibility_reason, job.location,
        job.posted.date().isoformat() if job.posted else "", date.today().isoformat(),
        job.source, job.url, job.apply_url, job.company_website, job.company_size, job.salary,
        job.fit_reason, job.gaps, " | ".join(job.key_requirements),
        "", "", "", "", "",
    ]


class SheetStore:
    """Jobs tab in a Google Sheet shared with a service account."""

    def __init__(self, sheet_id: str, creds_json: str, tab: str = "Jobs"):
        import gspread  # imported here so local tests don't need it
        from google.oauth2.service_account import Credentials

        creds = Credentials.from_service_account_info(
            json.loads(creds_json), scopes=["https://www.googleapis.com/auth/spreadsheets"])
        book = gspread.authorize(creds).open_by_key(sheet_id)
        try:
            self.ws = book.worksheet(tab)
        except gspread.WorksheetNotFound:
            self.ws = book.add_worksheet(title=tab, rows=2000, cols=len(COLUMNS))
        if self.ws.row_values(1) != COLUMNS:
            self.ws.update(range_name="A1", values=[COLUMNS])
            self.ws.freeze(rows=1)

    def seen_ids(self) -> set[str]:
        return set(self.ws.col_values(1)[1:])

    def clear(self) -> None:
        """Remove every job row, keep the header."""
        self.ws.batch_clear(["A2:X"])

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


def open_store():
    sheet_id = os.environ.get("SHEET_ID", "").strip()
    creds = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if sheet_id and creds:
        return SheetStore(sheet_id, creds)
    return CsvStore()
