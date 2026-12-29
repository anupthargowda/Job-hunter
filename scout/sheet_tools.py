"""Small helpers to look at or change the Jobs sheet from a chat, without a laptop.

  python -m scout.sheet_tools list                     print every job with its links
  python -m scout.sheet_tools set "Sortly" "Applied"   set Status on every row whose
                                                       company or title contains the text
"""
import sys

from scout.store import STATUSES, open_outreach_tab, open_store


def add_manual(path: str = "config/manual_jobs.csv") -> None:
    """Add jobs you found yourself (config/manual_jobs.csv) to the top of the sheet. Skips ones already there."""
    import csv
    import hashlib
    from datetime import date
    from .store import COLUMNS, priority_label
    store = open_store()
    have = {r.get("Job link", "") for r in store.rows()}
    new = []
    for j in csv.DictReader(open(path)):
        if j["link"] in have:
            continue
        row = dict.fromkeys(COLUMNS, "")
        row.update({"Job ID": hashlib.sha1(j["link"].encode()).hexdigest()[:12], "Status": j["status"],
                    "Job title": j["title"], "Company": j["company"], "Eligibility": "Open to India",
                    "Eligibility reason": "Added by hand: remote, India", "Location": j["location"],
                    "Date found": date.today().isoformat(), "Source": "Added by hand", "Job link": j["link"],
                    "Apply link": j["link"], "Company website": j["website"], "My notes": j["notes"],
                    "Priority": priority_label(date.today())})
        new.append([row[c] for c in COLUMNS])
    if new:
        store.ws.insert_rows(new, row=2, value_input_option="USER_ENTERED")
    print(f"Added {len(new)} jobs")


def restore_links() -> None:
    """Put back two Jobgether Lever links that fix-links replaced by mistake on 29 Dec."""
    store = open_store()
    good = {"32a76fbd": "https://jobs.lever.co/jobgether/32a76fbd-2d3d-4d5d-8b01-da842bf78c52/apply",
            "41a28258": "https://jobs.lever.co/jobgether/41a28258-8b1d-43b1-a533-10ad270a4206/apply"}
    for r in store.rows():
        for k, link in good.items():
            if k in r.get("Job link", ""):
                store.update_row(r["_row"], {"Apply link": link})
                print(f"restored row {r['_row']} | {r['Company']} | {r['Job title']}")


def fix_links() -> None:
    """Rows whose Apply link is a copy site (IIM Jobs, BeBee...): point Apply link to a careers-page search."""
    from .sources.google_jobs import careers_search, is_aggregator
    store = open_store()
    n = 0
    for r in store.rows():
        if r.get("Company") and is_aggregator(r.get("Apply link", "")):
            store.update_row(r["_row"], {"Apply link": careers_search(r["Company"], r["Job title"])})
            print(f"row {r['_row']} | {r['Status']} | {r['Company']} | {r['Job title']} | was {r['Apply link'][:60]}")
            n += 1
    print(f"Fixed {n} apply links")


def list_jobs() -> None:
    store = open_store()
    for r in store.rows():
        print(" | ".join([str(r["_row"]), r.get("Status", ""), r.get("Score", ""), r.get("Company", ""),
                          r.get("Job title", ""), r.get("Eligibility", ""), r.get("Location", ""),
                          r.get("Date posted", ""), r.get("Apply link", "") or r.get("Job link", "")]))


def set_status(match: str, status: str) -> int:
    if status not in STATUSES:
        raise SystemExit(f"Unknown status '{status}'. Use one of: {', '.join(STATUSES)}")
    store = open_store()
    needle = match.lower().strip()
    hits = 0
    for r in store.rows():
        hay = f"{r.get('Company', '')} {r.get('Job title', '')}".lower()
        if needle and needle in hay:
            store.update_row(r["_row"], {"Status": status})
            print(f"row {r['_row']}: {r.get('Company')} | {r.get('Job title')} -> {status}")
            hits += 1
    print(f"{hits} row(s) updated")
    return hits


def redo_outreach() -> None:
    """Retire drafts still waiting for approval and put their jobs back to Interested, so the
    next outreach run writes fresh drafts. Drafts already approved, sent or skipped are untouched."""
    store = open_store()
    tab = open_outreach_tab(store)
    job_ids = set()
    for r in tab.rows():
        if r.get("Status") in ("Awaiting approval", "Changes requested"):
            tab.update_row(r["_row"], {"Status": "Replaced"})
            job_ids.add(r.get("Job ID", ""))
            print(f"replaced draft for {r.get('Person')} at {r.get('Company')}")
    for r in store.rows():
        if r.get("Job ID") in job_ids and r.get("Status") == "Outreach ready":
            store.update_row(r["_row"], {"Status": "Interested"})
            print(f"job back to Interested: {r.get('Company')} | {r.get('Job title')}")


def cleanup(preview: bool = False) -> None:
    """Colour light red the jobs you haven't acted on that the current rules say aren't for you
    (on-site abroad, remote only within another country, US-only). Nothing is deleted."""
    from scout import filters, main
    from scout.models import Job
    settings = main.load_settings()
    store = open_store()
    drop = []
    for r in store.rows():
        if r.get("Status") not in ("Check eligibility", "New", "Shortlisted"):
            continue
        job = Job(title=r.get("Job title", ""), company=r.get("Company", ""), source=r.get("Source", ""),
                  url=r.get("Job link", ""), location=r.get("Location", ""),
                  description=r.get("Job description (for agents)", ""))
        label, why = filters.eligibility(job, settings)
        if label == "Not eligible":
            drop.append((r["_row"], r.get("Company"), r.get("Job title"), why))
    formats = []
    for row, company, title, why in sorted(drop):
        if not preview:
            store.update_row(row, {"Eligibility": "Not eligible", "Eligibility reason": why})
            formats.append({"range": f"A{row}:AF{row}",
                            "format": {"backgroundColor": {"red": 0.96, "green": 0.8, "blue": 0.8}}})
        print(f"{'would mark' if preview else 'marked'}: {company} | {title} ({why})")
    if formats:
        store.ws.batch_format(formats)
    print(f"{len(drop)} job(s) {'would be marked' if preview else 'marked'} in light red; nothing deleted")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "restore-links":
        restore_links()
    elif len(sys.argv) >= 2 and sys.argv[1] == "fix-links":
        fix_links()
    elif len(sys.argv) >= 2 and sys.argv[1] == "add-manual":
        add_manual()
    elif len(sys.argv) >= 2 and sys.argv[1] == "list":
        list_jobs()
    elif len(sys.argv) >= 2 and sys.argv[1] == "cleanup-preview":
        cleanup(preview=True)
    elif len(sys.argv) >= 2 and sys.argv[1] == "cleanup":
        cleanup()
    elif len(sys.argv) >= 2 and sys.argv[1] == "redo-outreach":
        redo_outreach()
    elif len(sys.argv) >= 4 and sys.argv[1] == "set":
        set_status(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
