"""Agent 1 - Job Scout. Run: python -m scout.main  (add --help for options)."""
from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path

import yaml

from . import filters, notify, scoring, store
from .models import Job
from .sources.base import SourceError
from .sources.company_boards import BOARD_READERS
from .sources.job_boards import BOARDS

ROOT = Path(__file__).resolve().parent.parent


def load_settings() -> dict:
    with (ROOT / "config" / "settings.yaml").open() as f:
        return yaml.safe_load(f)


def load_companies() -> list[dict]:
    with (ROOT / "config" / "companies.csv").open(newline="") as f:
        return [row for row in csv.DictReader(f) if row.get("slug") and row.get("ats")]


def collect(settings: dict, errors: list[str]) -> list[Job]:
    jobs: list[Job] = []
    sources = settings.get("sources", {})
    if sources.get("company_boards", True):
        for company in load_companies():
            reader = BOARD_READERS.get(company["ats"].strip().lower())
            if not reader:
                errors.append(f"{company['name']}: unknown ATS '{company['ats']}'")
                continue
            try:
                jobs += reader(company)
            except SourceError as exc:
                errors.append(f"{company['name']} ({company['ats']}/{company['slug']}): {exc}")
    for name, reader in BOARDS.items():
        if not sources.get(name, True):
            continue
        try:
            jobs += reader(settings)
        except SourceError as exc:
            errors.append(f"{name}: {exc}")
    return jobs


def process(raw: list[Job], settings: dict, seen: set[str]) -> tuple[list[Job], list[Job], int]:
    """Filter, label and score. Returns (saved jobs, shortlist, count of new jobs checked)."""
    unique: dict[str, Job] = {}
    for job in raw:
        if job.title and job.url and job.job_id not in seen:
            unique.setdefault(job.job_id, job)

    saved = []
    for job in unique.values():
        keep, senior = filters.role_ok(job, settings)
        if not keep or not filters.fresh_enough(job, settings):
            continue
        job.eligibility, job.eligibility_reason = filters.eligibility(job, settings)
        if job.eligibility == "Not eligible":
            continue
        scoring.score(job, settings, senior)
        if job.score >= settings["min_score"]:
            job.status = "Shortlisted"
        saved.append(job)

    saved.sort(key=lambda j: (j.score, -(j.age_days or 99)), reverse=True)
    shortlist = [j for j in saved if j.status == "Shortlisted"][: settings["digest_size"]]
    return saved, shortlist, len(unique)


def check_companies() -> None:
    """Try every company in companies.csv once and report which slugs work."""
    ok, bad = 0, []
    for company in load_companies():
        reader = BOARD_READERS.get(company["ats"].strip().lower())
        try:
            n = len(reader(company)) if reader else 0
            print(f"OK    {company['name']:<28} {n:>4} open jobs")
            ok += 1
        except SourceError as exc:
            print(f"FAIL  {company['name']:<28} {exc}")
            bad.append(f"{company['name']}: {exc}")
    print(f"\n{ok} working, {len(bad)} failing")
    notify.send_errors(bad)


def main() -> None:
    parser = argparse.ArgumentParser(description="Job Scout - Agent 1")
    parser.add_argument("--check-companies", action="store_true", help="test every company slug and report")
    parser.add_argument("--no-notify", action="store_true", help="don't send Telegram messages")
    args = parser.parse_args()

    if args.check_companies:
        check_companies()
        return

    settings = load_settings()
    errors: list[str] = []
    db = store.open_store()
    raw = collect(settings, errors)
    saved, shortlist, checked = process(raw, settings, db.seen_ids())
    db.append(saved)

    stats = {"date": date.today().isoformat(), "new": checked, "kept": len(saved)}
    print(f"Fetched {len(raw)} · new {checked} · saved {len(saved)} · shortlisted {len(shortlist)} · errors {len(errors)}")
    for e in errors:
        print("  source problem:", e)
    if not args.no_notify:
        notify.send_digest(shortlist, stats)
        notify.send_errors(errors)


if __name__ == "__main__":
    main()
