"""Agent 1 - Job Scout. Run: python -m scout.main  (add --help for options)."""
from __future__ import annotations

import argparse
import csv
import os
from datetime import date
from pathlib import Path

import yaml

from . import filters, notify, scoring, store
from .models import Job
from .sources.base import SourceError
from .sources.company_boards import BOARD_READERS
from .sources.funded import recently_funded
from .sources.job_boards import BOARDS

ROOT = Path(__file__).resolve().parent.parent
FUNNEL: dict[str, int] = {}  # how many jobs survive each filter, for the run report
DROPPED: list[Job] = []      # recent PM jobs dropped as not eligible, shown in the run report


def load_settings() -> dict:
    with (ROOT / "config" / "settings.yaml").open() as f:
        return yaml.safe_load(f)


def load_companies(path: str = "") -> list[dict]:
    with (ROOT / (path or "config/companies.csv")).open(newline="") as f:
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
    if sources.get("recently_funded", True):
        jobs += recently_funded(settings, errors)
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
    FUNNEL.update(collected=len(raw), new=len(unique), pm_title=0, recent=0, eligible=0)
    for job in unique.values():
        keep, senior = filters.role_ok(job, settings)
        if not keep:
            continue
        FUNNEL["pm_title"] += 1
        if not filters.fresh_enough(job, settings):
            continue
        FUNNEL["recent"] += 1
        reason = filters.unwanted(job, settings)
        if reason:
            job.eligibility, job.eligibility_reason = "Not eligible", reason
            DROPPED.append(job)
            continue
        job.eligibility, job.eligibility_reason = filters.eligibility(job, settings)
        if job.eligibility == "Not eligible":
            DROPPED.append(job)
            continue
        FUNNEL["eligible"] += 1
        scoring.score(job, settings, senior)
        if job.score < settings.get("min_save_score", 0):
            continue  # weak match: not worth a row in your sheet
        if job.eligibility == "Check":
            job.status = "Check eligibility"
        elif job.score >= settings["min_score"] and job.eligibility in filters.STRONG:
            job.status = "Shortlisted"
        saved.append(job)

    # Newest postings first (jobs with no date go last); the shortlist keeps the same order
    saved.sort(key=lambda j: (j.posted is not None, j.posted or 0), reverse=True)
    shortlist = [j for j in saved if j.status == "Shortlisted"][: settings["digest_size"]]
    return saved, shortlist, len(unique)


def write_run_summary(raw: list[Job], saved: list[Job], errors: list[str]) -> None:
    """On GitHub, show the results as a table on the run's page (Summary)."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    by_source: dict[str, int] = {}
    for j in raw:
        by_source[j.source] = by_source.get(j.source, 0) + 1
    lines = ["## Job Scout results", "",
             f"**{len(raw)} jobs collected** · **{len(saved)} kept after filters** · {len(errors)} source problems", "",
             "### Jobs collected per source", "", "| Source | Jobs |", "| --- | --- |"]
    lines += [f"| {s} | {n} |" for s, n in sorted(by_source.items())] or ["| (none) | 0 |"]
    if FUNNEL:
        lines += ["", "### How the filters narrowed it down", "", "| Step | Jobs left |", "| --- | --- |",
                  f"| Collected from all sources | {FUNNEL.get('collected', 0)} |",
                  f"| New (not seen before) | {FUNNEL.get('new', 0)} |",
                  f"| Product manager titles at the right level | {FUNNEL.get('pm_title', 0)} |",
                  f"| Posted in the last 7 days | {FUNNEL.get('recent', 0)} |",
                  f"| Open to India, Bangalore hybrid, sponsorship, or to check | {FUNNEL.get('eligible', 0)} |",
                  f"| Score 7+ (shortlist) | {sum(1 for j in saved if j.status == 'Shortlisted')} |"]
    lines += ["", "### Kept jobs (best first)", "", "| Score | Title | Company | Eligibility | Location | Link |",
              "| --- | --- | --- | --- | --- | --- |"]
    for j in saved[:50]:
        clean = lambda t: str(t).replace("|", "/")
        lines.append(f"| {j.score} | {clean(j.title)} | {clean(j.company)} | {j.eligibility} | "
                     f"{clean(j.location)[:40]} | [open]({j.url}) |")
    if DROPPED:
        lines += ["", "### Recent PM jobs dropped as not open to India", "", "| Title | Company | Location | Reason |",
                  "| --- | --- | --- | --- |"]
        lines += [f"| {str(j.title).replace('|', '/')} | {j.company} | {str(j.location)[:40]} | {j.eligibility_reason} |"
                  for j in DROPPED[:40]]
    if errors:
        lines += ["", "### Source problems", ""] + [f"- {e}" for e in errors]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def check_companies(path: str = "") -> None:
    """Try every company in companies.csv (or another file) once and report which slugs work."""
    ok, bad = 0, []
    companies = load_companies(path) if path else load_companies()
    for company in companies:
        reader = BOARD_READERS.get(company["ats"].strip().lower())
        try:
            n = len(reader(company)) if reader else 0
            print(f"OK    {company['name']:<28} {n:>4} open jobs")
            ok += 1
        except SourceError as exc:
            print(f"FAIL  {company['name']:<28} {exc}")
            bad.append(f"{company['name']}: {exc}")
    print(f"\n{ok} working, {len(bad)} failing")
    if not path:
        notify.send_errors(bad)


def main() -> None:
    parser = argparse.ArgumentParser(description="Job Scout - Agent 1")
    parser.add_argument("--check-companies", action="store_true", help="test every company slug and report")
    parser.add_argument("--probe", default="", help="test the companies in another CSV, no alerts")
    parser.add_argument("--no-notify", action="store_true", help="don't send Telegram messages")
    parser.add_argument("--rebuild", action="store_true", help="clear the sheet and re-check all jobs with today's rules")
    parser.add_argument("--test-telegram", action="store_true", help="send one test message to your phone")
    args = parser.parse_args()

    if args.check_companies or args.probe:
        check_companies(args.probe)
        return
    if args.test_telegram:
        ok = notify._send("<b>Job Scout is connected</b>\nYour daily shortlist will arrive here every morning at 7:00 AM.")
        tok = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        cid = os.environ.get("TELEGRAM_CHAT_ID", "")
        print(f"Token: {len(tok.strip())} characters, looks like a token: {bool(__import__('re').search(r'\d{6,}:[A-Za-z0-9_-]{20,}', tok))}")
        print(f"Chat ID: {len(cid.strip())} characters, digits only: {cid.strip().lstrip('-').isdigit()}")
        print("Telegram test message sent" if ok else "Telegram test message FAILED")
        raise SystemExit(0 if ok else 1)

    settings = load_settings()
    errors: list[str] = []
    db = store.open_store()
    if args.rebuild:
        db.clear()
        print("Sheet cleared; re-checking all jobs with the current rules")
    raw = collect(settings, errors)
    saved, shortlist, checked = process(raw, settings, db.seen_ids())
    db.append(saved)
    if hasattr(db, "refresh_priority"):
        print("Priority:", db.refresh_priority())

    write_run_summary(raw, saved, errors)
    stats = {"date": date.today().isoformat(), "new": checked, "kept": len(saved)}
    print(f"Fetched {len(raw)} · new {checked} · saved {len(saved)} · shortlisted {len(shortlist)} · errors {len(errors)}")
    print("Filter funnel:", FUNNEL)
    for j in saved:
        print(f"  saved: [{j.status}] {j.score}/10 | {j.title} | {j.company} | {j.location} | {j.eligibility}: {j.eligibility_reason}")
    for j in DROPPED[:0]:
        print(f"  not eligible: {j.title} | {j.company} | {j.location} | {j.eligibility_reason}")
    by_source: dict[str, int] = {}
    for j in raw:
        by_source[j.source] = by_source.get(j.source, 0) + 1
    print("Jobs per source:", by_source)
    for e in errors:
        print("  source problem:", e)
    if not args.no_notify:
        notify.send_digest(shortlist, stats)
        notify.send_errors(errors)


if __name__ == "__main__":
    main()
